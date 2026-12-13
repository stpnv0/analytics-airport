"""Однократный импорт YAML-дашборда перед запуском Superset."""

import json
import os
import re
from pathlib import Path

import yaml
from sqlalchemy.engine import make_url
from superset.app import create_app
from superset.extensions import db
from superset.utils.decorators import transaction

ROOT = Path(__file__).with_name("dashboard")


def load_bundle():
    schema = os.getenv("CLICKHOUSE_DATABASE", "flights")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema):
        raise ValueError("Некорректное имя базы ClickHouse")

    files = {}
    for path in ROOT.rglob("*.yaml"):
        name = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8")
        if name.startswith("databases/"):
            config = yaml.safe_load(text)
            url = make_url(config["sqlalchemy_uri"]).set(
                username=os.getenv("CLICKHOUSE_USER", "default"),
                password=os.environ["CLICKHOUSE_PASSWORD"],
                database=schema,
            )
            config["sqlalchemy_uri"] = url.render_as_string(hide_password=False)
            text = yaml.safe_dump(config)
        elif name.startswith("datasets/"):
            dataset = yaml.safe_load(text)
            dataset["sql"] = dataset["sql"].replace(f"`{dataset['schema']}`.", f"`{schema}`.")
            dataset["schema"] = schema
            text = yaml.safe_dump(dataset, allow_unicode=True)
        files[name] = text
    return files


@transaction()
def main():
    from superset.commands.dashboard.importers.dispatcher import ImportDashboardsCommand
    from superset.models.dashboard import Dashboard
    from superset.utils.core import override_user

    from superset import security_manager

    dashboards = db.session.query(Dashboard).filter_by(slug="flight-operations")
    if dashboards.first():
        print("Дашборд уже существует, импорт пропущен")
        return

    user = security_manager.find_user(username=os.getenv("SUPERSET_ADMIN_USER", "admin"))
    if not user:
        raise RuntimeError("Не найден администратор Superset")
    with override_user(user=user):
        ImportDashboardsCommand(load_bundle()).run()

    # Superset 6.1 обновляет ID исключений, но оставляет старые ID в chartsInScope.
    dashboard = dashboards.one()
    metadata = json.loads(dashboard.json_metadata)
    for control in metadata["native_filter_configuration"]:
        excluded = control["scope"]["excluded"]
        control["chartsInScope"] = [c.id for c in dashboard.slices if c.id not in excluded]
    dashboard.json_metadata = json.dumps(metadata, ensure_ascii=False)
    print("Дашборд импортирован из YAML")


if __name__ == "__main__":
    with create_app().app_context():
        main()
