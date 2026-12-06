"""deployctl command line.

  deployctl status                          what is running now
  deployctl releases [SERVICE]              versions that can be deployed
  deployctl deploy SERVICE VERSION          ship a new version
  deployctl config SERVICE --set KEY=VALUE  change a setting (no new version)
  deployctl rollback SERVICE                undo the last change
  deployctl history [SERVICE]               who changed what, when
"""

from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from cicd import compose, db, releases, state
from cicd.config import CONFIG_KEYS, DEFAULT_ACTOR, HEALTH_TIMEOUT_S, SERVICES
from cicd.state import ServiceState

app = typer.Typer(help="Deploy simulator for ShopLite (plays the role of a CI/CD system).", no_args_is_help=True)
console = Console()

ServiceArg = Annotated[str, typer.Argument(help=f"One of: {', '.join(SERVICES)}")]
ActorOpt = Annotated[str, typer.Option("--by", help="Who triggered the change")]


def _check_service(service: str) -> None:
    if service not in SERVICES:
        console.print(f"[red]Unknown service '{service}'.[/] Choose one of: {', '.join(SERVICES)}")
        raise typer.Exit(1)


def _ensure_tracking(service: str) -> None:
    db.ensure_schema()
    if not db.has_history(service):
        db.record_baseline(service, state.current(service))


def summarize_change(old_version, new_version, old_config: dict, new_config: dict) -> str:
    """Human-readable diff, e.g. 'v1.0.0 -> v1.1.0' or 'DB_POOL_SIZE 10 -> 5'."""
    parts = []
    if old_version != new_version:
        parts.append(f"v{old_version} -> v{new_version}")
    for key in sorted(set(old_config) | set(new_config)):
        if old_config.get(key) != new_config.get(key):
            parts.append(f"{key} {old_config.get(key)} -> {new_config.get(key)}")
    return ", ".join(parts) or "no change"


def _apply(service: str, kind: str, new: ServiceState, note: str, actor: str) -> None:
    """The deploy pipeline: record -> write desired state -> recreate container -> wait for health -> record result."""
    _ensure_tracking(service)
    old = state.current(service)
    if old == new:
        console.print(f"[yellow]{service} already runs {old.describe()}. Nothing to deploy.[/]")
        raise typer.Exit(0)

    description = f"{summarize_change(old.version, new.version, old.config, new.config)} | {note}"
    deployment_id = db.start(service, kind, old, new, description, actor)
    console.print(f"[bold]Deployment #{deployment_id}[/] {kind}: {service} {old.describe()} -> {new.describe()}")

    state.write(service, new)
    try:
        console.print("  recreating container ...")
        compose.recreate(service)
    except compose.ComposeError as exc:
        state.write(service, old)  # put the desired state back; the old container is still running
        db.finish(deployment_id, "failed")
        console.print(f"[red]  docker compose failed:[/] {exc}")
        raise typer.Exit(1) from exc

    console.print("  waiting for health check ...")
    status, waited = compose.wait_healthy(service, HEALTH_TIMEOUT_S)
    if status == "healthy":
        db.finish(deployment_id, "succeeded")
        console.print(f"[green]  healthy after {waited:.1f}s. Deployment #{deployment_id} succeeded.[/]")
    else:
        db.finish(deployment_id, "failed")
        console.print(f"[red]  health is '{status}' after {waited:.0f}s. Deployment #{deployment_id} failed.[/]")
        console.print(f"  Hint: deployctl rollback {service}")
        raise typer.Exit(1)


@app.command()
def deploy(
    service: ServiceArg,
    version: Annotated[str, typer.Argument(help="Version from releases.yaml")],
    by: ActorOpt = DEFAULT_ACTOR,
) -> None:
    """Deploy a new VERSION of SERVICE (keeps its current settings)."""
    _check_service(service)
    try:
        note = releases.notes(service, version)
    except releases.UnknownRelease as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(1) from exc
    current = state.current(service)
    _apply(service, "deploy", ServiceState(version, current.config), f"Release notes: {note}", by)


@app.command()
def config(
    service: ServiceArg,
    set_: Annotated[list[str], typer.Option("--set", help="KEY=VALUE, repeatable")],
    by: ActorOpt = DEFAULT_ACTOR,
) -> None:
    """Change settings of SERVICE without a new version (a config deploy)."""
    _check_service(service)
    current = state.current(service)
    new_config = dict(current.config)
    for item in set_:
        key, sep, value = item.partition("=")
        if not sep or key not in CONFIG_KEYS:
            console.print(f"[red]Invalid --set '{item}'.[/] Allowed keys: {', '.join(CONFIG_KEYS)}")
            raise typer.Exit(1)
        new_config[key] = value
    _apply(service, "config", ServiceState(current.version, new_config), "Config change", by)


@app.command()
def rollback(service: ServiceArg, by: ActorOpt = DEFAULT_ACTOR) -> None:
    """Undo the most recent successful change to SERVICE."""
    _check_service(service)
    _ensure_tracking(service)
    last = db.last_change(service)
    if last is None:
        console.print(f"[yellow]{service} has no change to roll back (only its baseline).[/]")
        raise typer.Exit(0)
    target = ServiceState(last["from_version"], dict(last["from_config"]))
    _apply(service, "rollback", target, f"Rollback of deployment #{last['id']}", by)


@app.command()
def status() -> None:
    """Show what each service runs right now."""
    table = Table(title="ShopLite services")
    for col in ("service", "version", "settings", "health"):
        table.add_column(col)
    for service in SERVICES:
        current = state.current(service)
        settings = ", ".join(f"{k}={v}" for k, v in sorted(current.config.items()))
        health = compose.health(service)
        colour = "green" if health == "healthy" else "red"
        table.add_row(service, current.version, settings, f"[{colour}]{health}[/]")
    console.print(table)


@app.command("releases")
def list_releases(service: Annotated[str | None, typer.Argument()] = None) -> None:
    """List deployable versions and their release notes."""
    table = Table(title="Release catalogue")
    for col in ("service", "version", "notes", "running"):
        table.add_column(col)
    for svc, versions in releases.catalogue().items():
        if service and svc != service:
            continue
        running = state.current(svc).version
        for version, note in versions.items():
            table.add_row(svc, version, note, "[green]<- running[/]" if version == running else "")
    console.print(table)


@app.command()
def history(
    service: Annotated[str | None, typer.Argument()] = None,
    limit: Annotated[int, typer.Option(help="Max rows")] = 20,
) -> None:
    """Show the deploy history, newest first."""
    db.ensure_schema()
    table = Table(title="Deploy history")
    for col in ("#", "time (UTC)", "service", "kind", "change", "by", "status"):
        table.add_column(col)
    for row in db.history(service, limit):
        if row["kind"] == "baseline":
            change = f"v{row['to_version']}"
        else:
            change = summarize_change(
                row["from_version"], row["to_version"], row["from_config"], row["to_config"]
            )
        colour = {"succeeded": "green", "failed": "red"}.get(row["status"], "yellow")
        table.add_row(
            str(row["id"]),
            row["started_at"].strftime("%Y-%m-%d %H:%M:%S"),
            row["service"],
            row["kind"],
            change,
            row["deployed_by"],
            f"[{colour}]{row['status']}[/]",
        )
    console.print(table)


if __name__ == "__main__":
    app()
