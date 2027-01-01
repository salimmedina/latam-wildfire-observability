"""Ejecuta notebooks de la carpeta Git del workspace y espera el resultado.

Uso: python scripts/run_notebook.py <rama> <config> <notebook> [<notebook> ...] [clave=valor ...]
Varios notebooks se ejecutan en paralelo. Requiere DATABRICKS_HOST y abre el navegador si no hay sesión.
"""
import sys
from datetime import timedelta

from databricks.sdk import WorkspaceClient
from databricks.sdk.errors import OperationFailed
from databricks.sdk.service import compute, jobs

from pathlib import Path


def main(branch: str, config: str, *args: str) -> int:
    w = WorkspaceClient(auth_type="external-browser")
    folder = f"/Users/{w.current_user.me().user_name}/latam-wildfire-observability"
    w.repos.update(w.workspace.get_status(folder).object_id, branch=branch)
    notebooks = [a for a in args if "=" not in a]
    parameters = {"config": config, **dict(a.split("=", 1) for a in args if "=" in a)}
    requirements = (Path(__file__).parents[1] / "requirements.txt").read_text().split()
    tasks = [
        jobs.SubmitTask(
            task_key=Path(n).stem,
            environment_key="default",
            disable_auto_optimization=True,  # sin reintentos automáticos: gastan cuota
            notebook_task=jobs.NotebookTask(
                notebook_path=f"{folder}/{n.removesuffix('.py')}", base_parameters=parameters
            ),
        )
        for n in notebooks
    ]
    environment = jobs.JobEnvironment(
        "default", compute.Environment(environment_version="4", dependencies=requirements)
    )
    waiter = w.jobs.submit(run_name=f"manual-{config}", tasks=tasks, environments=[environment])
    try:
        waiter.result(timeout=timedelta(hours=2))
    except OperationFailed:
        pass
    failed = 0
    for task in w.jobs.get_run(waiter.run_id).tasks:
        state = task.state.result_state.value if task.state.result_state else "?"
        output = w.jobs.get_run_output(task.run_id)
        print(task.task_key, state, output.notebook_output.result if output.notebook_output else "")
        if state != "SUCCESS":
            failed = 1
            print(output.error, (output.error_trace or "")[-3000:], sep="\n")
    return failed


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
