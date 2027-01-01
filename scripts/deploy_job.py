"""Crea o actualiza el job de resources/jobs/wildfire_pipeline.yml.

Uso: python scripts/deploy_job.py <config>   (requiere DATABRICKS_HOST)
"""
import sys
from pathlib import Path

import yaml
from databricks.sdk import WorkspaceClient


def main(config: str) -> None:
    w = WorkspaceClient(auth_type="external-browser")
    email = w.current_user.me().user_name
    text = (Path(__file__).parents[1] / "resources" / "jobs" / "wildfire_pipeline.yml").read_text()
    folder = f"/Users/{email}/latam-wildfire-observability"
    for name, value in {"folder": folder, "config": config, "email": email}.items():
        text = text.replace("${%s}" % name, value)
    settings = yaml.safe_load(text)
    existing = next(iter(w.jobs.list(name=settings["name"])), None)
    if existing:
        w.api_client.do("POST", "/api/2.2/jobs/reset", body={"job_id": existing.job_id, "new_settings": settings})
        print("actualizado", existing.job_id)
    else:
        print("creado", w.api_client.do("POST", "/api/2.2/jobs/create", body=settings)["job_id"])


if __name__ == "__main__":
    main(*sys.argv[1:])
