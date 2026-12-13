-- Схема рейсов: Docker ClickHouse выполняет файл при инициализации чистого тома.
-- Оставляйте разделитель команд в конце строки: тесты применяют тот же DDL по HTTP.

CREATE DATABASE IF NOT EXISTS `flights`;

CREATE TABLE IF NOT EXISTS `flights`.flight_storage_metadata (scenario String)
ENGINE = MergeTree ORDER BY tuple();

CREATE TABLE IF NOT EXISTS `flights`.airports (
    airport_id UInt32, iata_code String, name String, city String, timezone String
) ENGINE = MergeTree ORDER BY airport_id;

CREATE TABLE IF NOT EXISTS `flights`.airlines (
    airline_id UInt32, code String, name String
) ENGINE = MergeTree ORDER BY airline_id;

CREATE TABLE IF NOT EXISTS `flights`.flight_schedule (
    flight_id String,
    departure_airport_id UInt32, arrival_airport_id UInt32, airline_id UInt32,
    published_at DateTime64(6, 'UTC'),
    scheduled_departure_at DateTime64(6, 'UTC'),
    scheduled_arrival_at DateTime64(6, 'UTC'),
    aircraft_type String, seat_capacity UInt32,
    INDEX schedule_id flight_id TYPE bloom_filter GRANULARITY 1
) ENGINE = MergeTree
PARTITION BY toYYYYMM(scheduled_departure_at)
ORDER BY (published_at, flight_id);

CREATE TABLE IF NOT EXISTS `flights`.flight_events (
    flight_id String, event_type String, event_at DateTime64(6, 'UTC'),
    event_airport_id UInt32,
    passenger_count Nullable(UInt32), disruption_reason Nullable(String),
    INDEX event_id flight_id TYPE bloom_filter GRANULARITY 1
) ENGINE = MergeTree
PARTITION BY toYYYYMM(event_at)
ORDER BY (event_at, flight_id, event_type);

CREATE TABLE IF NOT EXISTS `flights`.flight_departures_hourly (
    departure_hour_utc DateTime('UTC'),
    departure_airport_id UInt32, arrival_airport_id UInt32, airline_id UInt32,
    planned_count UInt64, departed_count UInt64, arrived_count UInt64,
    cancelled_count UInt64, on_time_departure_count UInt64,
    on_time_arrival_count UInt64, passenger_sum UInt64, completed_seat_sum UInt64
) ENGINE = SummingMergeTree
PARTITION BY toYYYYMM(departure_hour_utc)
ORDER BY (departure_hour_utc, departure_airport_id, arrival_airport_id, airline_id);

CREATE MATERIALIZED VIEW IF NOT EXISTS `flights`.mv_flight_schedule_hourly
TO `flights`.flight_departures_hourly AS
SELECT toStartOfHour(scheduled_departure_at) AS departure_hour_utc,
       departure_airport_id, arrival_airport_id, airline_id,
       count() AS planned_count
FROM `flights`.flight_schedule
GROUP BY departure_hour_utc, departure_airport_id, arrival_airport_id, airline_id;

CREATE MATERIALIZED VIEW IF NOT EXISTS `flights`.mv_flight_events_hourly
TO `flights`.flight_departures_hourly AS
SELECT toStartOfHour(s.scheduled_departure_at) AS departure_hour_utc,
       s.departure_airport_id AS departure_airport_id,
       s.arrival_airport_id AS arrival_airport_id, s.airline_id AS airline_id,
       countIf(e.event_type = 'departed') AS departed_count,
       countIf(e.event_type = 'arrived') AS arrived_count,
       countIf(e.event_type = 'cancelled') AS cancelled_count,
       countIf(e.event_type = 'departed' AND
               e.event_at < s.scheduled_departure_at + INTERVAL 15 MINUTE)
           AS on_time_departure_count,
       countIf(e.event_type = 'arrived' AND
               e.event_at < s.scheduled_arrival_at + INTERVAL 15 MINUTE)
           AS on_time_arrival_count,
       sumIf(ifNull(e.passenger_count, 0), e.event_type = 'arrived') AS passenger_sum,
       sumIf(s.seat_capacity, e.event_type = 'arrived') AS completed_seat_sum
FROM `flights`.flight_events AS e
INNER JOIN `flights`.flight_schedule AS s ON e.flight_id = s.flight_id
GROUP BY departure_hour_utc, departure_airport_id, arrival_airport_id, airline_id;

CREATE VIEW IF NOT EXISTS `flights`.v_flight_details AS
WITH
    now64(6, 'UTC') AS as_of,
    (t1, t2) -> dateDiff('microsecond', t1, t2) / 60000000.0 AS minutes_between,
    events_by_flight AS (
        SELECT flight_id,
               minOrNullIf(event_at, event_type = 'departed') AS actual_departure_at,
               minOrNullIf(event_at, event_type = 'arrived') AS actual_arrival_at,
               minOrNullIf(event_at, event_type = 'cancelled') AS cancelled_at,
               anyOrNull(passenger_count) AS passenger_count,
               anyOrNull(disruption_reason) AS disruption_reason
        FROM `flights`.flight_events
        WHERE event_at <= as_of
        GROUP BY flight_id
    )
SELECT flight_id, departure_airport_id, arrival_airport_id, airline_id,
       o.iata_code AS departure_iata_code, o.name AS departure_airport_name,
       o.timezone AS departure_timezone,
       d.iata_code AS arrival_iata_code, d.name AS arrival_airport_name,
       a.code AS airline_code, a.name AS airline_name,
       published_at, scheduled_departure_at, scheduled_arrival_at,
       actual_departure_at, actual_arrival_at, cancelled_at,
       minutes_between(scheduled_departure_at, actual_departure_at) AS departure_delay_minutes,
       minutes_between(scheduled_arrival_at, actual_arrival_at) AS arrival_delay_minutes,
       aircraft_type, seat_capacity, passenger_count, disruption_reason,
       multiIf(cancelled_at IS NOT NULL, 'cancelled',
               actual_arrival_at IS NOT NULL, 'completed',
               actual_departure_at IS NOT NULL, 'in_flight', 'planned') AS status,
       if(status = 'planned' AND scheduled_departure_at <= as_of,
          minutes_between(scheduled_departure_at, as_of), NULL) AS waiting_minutes
FROM `flights`.flight_schedule AS s
LEFT JOIN events_by_flight USING (flight_id)
LEFT JOIN `flights`.airports AS o ON o.airport_id = s.departure_airport_id
LEFT JOIN `flights`.airports AS d ON d.airport_id = s.arrival_airport_id
LEFT JOIN `flights`.airlines AS a USING (airline_id)
WHERE s.published_at <= as_of;
