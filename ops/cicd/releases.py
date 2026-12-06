"""Release catalogue: which versions exist and their release notes."""

import yaml

from cicd.config import RELEASES_FILE


class UnknownRelease(Exception):
    pass


def catalogue() -> dict[str, dict[str, str]]:
    data = yaml.safe_load(RELEASES_FILE.read_text(encoding="utf-8"))
    return {svc: {str(v): str(n) for v, n in versions.items()} for svc, versions in data["services"].items()}


def notes(service: str, version: str) -> str:
    versions = catalogue().get(service, {})
    if version not in versions:
        known = ", ".join(versions) or "none"
        raise UnknownRelease(f"{service} {version} was never built. Known versions: {known}")
    return versions[version]
