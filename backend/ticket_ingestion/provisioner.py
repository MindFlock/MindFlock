"""Environment provisioner: clone repo, uv sync, branch, launch Cursor."""

import asyncio
import logging
import re
from pathlib import Path

from backend.ticket_ingestion._subprocess import run_capture
from backend.ticket_ingestion.clone_transport import (
    apply_transport,
    clone_failure_hint,
    resolve_transport,
    run_network_git,
)
from backend.ticket_ingestion.config import PipelineConfig
from backend.ticket_ingestion.make_room import NoRoom, make_room
from backend.ticket_ingestion.models import ProvisionedEnvironment, Ticket
from backend.workspace_setup import (
    pin_cache_env,
    resolve_setup_commands,
    run_setup_commands_async,
    seed_caches,
)

_logger = logging.getLogger(__name__)


def _slugify(text: str, max_len: int = 40) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    if len(slug) > max_len:
        slug = slug[:max_len].rstrip("-")
    return slug or "story"


def _branch_name_for(story: Ticket) -> str:
    # feature/<slug>/<name>. For Shortcut the slug is sc-<id>, so this stays
    # byte-identical to the historic feature/sc-<id>/<name> scheme.
    return f"feature/{story.slug}/{_slugify(story.name)}"


_WINDOW_POLL_ATTEMPTS = 30
_WINDOW_POLL_INTERVAL = 1.0

# Wall-clock caps so a hung subprocess (e.g. a clone over a stalled TCP
# connection) fails the story instead of wedging the whole pipeline forever.
_NETWORK_GIT_TIMEOUT = 600.0  # clone / anything hitting the network
_LOCAL_CMD_TIMEOUT = 120.0  # local git ops and small helper commands


def _open_ide_on_ticket() -> bool:
    """Settings → IDE "Open IDE when a ticket starts" (``engine.open_cursor``).
    This standalone path always opened the IDE before the switch existed, so it
    stays on unless the switch (or config.toml) says otherwise — and if the
    engine half of the package doesn't import (the reason this path runs)."""
    try:
        from backend.session.provisioned import open_ide_on_ticket
    except Exception:  # noqa: BLE001
        return True
    return open_ide_on_ticket(default=True)


def _script_waits_for_approval(script: Path, story: Ticket) -> bool:
    """True when the repository's ``auto_fix_precommit_hook.py`` must not run
    yet: its exact text isn't one a person approved for this repository
    (:mod:`backend.web.core.setup_trust`, kind ``script`` — the same gate as
    ``session/provisioned.py``'s copy of this step). The request then waits
    in the person's To-do, keyed by the workspace path, and approving runs
    the script there. Unsure (the check itself failed) also means don't run.
    Blocking: call it off the event loop."""
    try:
        from backend.web.core import setup_trust as _trust

        text = _trust.pinned_text(
            _trust.script_text(str(script.parent)), "", str(script.parent)
        )
        waiting = bool(
            text
            and _trust.gate(
                _trust.KIND_SCRIPT,
                text,
                str(script.parent),
                wt_path=str(script.parent),
            )
        )
    except Exception as err:  # noqa: BLE001 — unsure = don't run it
        _logger.warning(
            "Couldn't check %s's approval for story %s (%s); not run",
            script,
            story.id,
            err,
        )
        return True
    if waiting:
        _logger.warning(
            "%s is new or changed and waits for your approval (story %s); not run",
            script,
            story.id,
        )
    return waiting


class ProvisioningError(Exception):
    """Raised when provisioning a workspace fails."""


class EnvironmentProvisioner:
    def __init__(self, config: PipelineConfig) -> None:
        self.config = config

    async def provision(self, story: Ticket) -> ProvisionedEnvironment:
        branch_name = _branch_name_for(story)
        directory = Path(self.config.workspace_dir) / branch_name.replace("/", "-")
        _logger.info(
            # %s, not %d: Ticket.id is the provider-native id and is a string
            # for Jira (PROJ-42), Linear (ENG-9) and Asana (gid). %d makes
            # logging raise TypeError and DROP the record entirely.
            "Provisioning workspace for story %s at %s (branch: %s)",
            story.id,
            directory,
            branch_name,
        )

        await self._git_clone(story, directory)
        await self._git_checkout(story, directory, branch_name)
        await self._run_setup_commands(story, directory)
        pin_cache_env(directory, self.config.caches)
        seed_caches(self.config.caches, directory, log_prefix=f"story {story.id}")
        if _open_ide_on_ticket():
            await self._launch_cursor(story, directory)
        await self._install_precommit_log_wrapper(story, directory)
        window_id = 0
        _logger.info("Workspace ready for story %s.", story.id)

        return ProvisionedEnvironment(
            directory=directory,
            branch_name=branch_name,
            cursor_window_id=window_id,
        )

    async def _run(
        self,
        *args: str,
        cwd: str | None = None,
        timeout: float = _LOCAL_CMD_TIMEOUT,
    ) -> tuple[int, bytes, bytes]:
        # The rc-124 timeout convention lives in the shared helper so it can't
        # drift from the PR-provisioner / cache-refresher copies (a timed-out
        # command still surfaces as a normal ProvisioningError to callers).
        return await run_capture(*args, cwd=cwd, timeout=timeout)

    async def _git_clone(self, story: Ticket, directory: Path) -> None:
        try:
            await self._clone_into(story, directory)
        except NoRoom as exc:
            raise ProvisioningError(f"Story {story.id}: {exc}") from exc

    async def _clone_into(self, story: Ticket, directory: Path) -> None:
        make_room(directory, "story %s" % story.id)
        # Clone into a sibling temp dir to avoid races with background processes
        # (e.g. Excalidraw MCP, Cursor) that may recreate `directory` mid-clone
        # and drop log files into it, which would break `git clone <existing-nonempty>`.
        tmp_dir = directory.with_name(directory.name + ".clone-tmp")
        make_room(tmp_dir, "story %s" % story.id)
        directory.parent.mkdir(parents=True, exist_ok=True)
        # Multi-repo ingestion: clone the ticket's own source repo when set,
        # else the global default. The URL is used as configured — apply_transport
        # only respells it when the user explicitly asked for ssh/https.
        clone_url = apply_transport(
            getattr(story, "repo_url", "") or self.config.repo_url,
            resolve_transport(self.config),
        )
        _logger.info("Cloning %s for story %s into %s", clone_url, story.id, directory)
        # run_network_git, not self._run: a clone with nobody at the keyboard
        # must fail fast on a missing credential instead of blocking on a prompt.
        rc, _, stderr = await run_network_git(
            "git",
            "clone",
            "--depth=1",
            clone_url,
            str(tmp_dir),
            timeout=_NETWORK_GIT_TIMEOUT,
        )
        if rc != 0:
            msg = stderr.decode(errors="replace").strip()
            from backend.web.core import removals

            # What a failed clone leaves is not proven ours (git removes
            # what it made): moved to the holding folder, never deleted.
            removals.remove(
                str(tmp_dir),
                "what was at a ticket clone's path when its clone failed",
                kind="clone_failed",
            )
            raise ProvisioningError(
                f"Git clone failed for story {story.id}: {msg} "
                f"[{clone_failure_hint(clone_url)}]"
            )
        make_room(directory, "story %s" % story.id)
        tmp_dir.rename(directory)

    async def _run_setup_commands(self, story: Ticket, directory: Path) -> None:
        """Run the configured (or auto-detected) workspace setup commands.

        Failures warn and continue: a workspace with a failed optional step is
        still useful to the agent, which can re-run the step itself with the
        error in front of it.
        """
        commands = resolve_setup_commands(self.config.setup_commands, directory)
        await run_setup_commands_async(
            commands, directory, log_prefix=f"story {story.id}"
        )

    async def _git_checkout(
        self, story: Ticket, directory: Path, branch_name: str
    ) -> None:
        _logger.info("Creating branch %s for story %s", branch_name, story.id)
        from backend.web.core import holding

        # -B with no start point: the branch at HEAD; one that exists with
        # commits HEAD lacks keeps its tip first (holding.move_branch).
        ok, msg = await asyncio.to_thread(
            holding.move_branch,
            str(directory),
            branch_name,
            "HEAD",
            f"story {story.id}'s branch",
            how="checkout",
            label="story",
            title=f"story {story.id}",
        )
        if not ok:
            raise ProvisioningError(f"git checkout failed for story {story.id}: {msg}")

    async def _launch_cursor(self, story: Ticket, directory: Path) -> None:
        from backend.config import ide as _ide
        from backend.web.core import ide_launch as _ide_launch

        _logger.info("Opening %s for story %s", _ide.ide_name(), story.id)
        try:
            # launch_ide is sync (fire-and-forget Popen); run it off-loop.
            await asyncio.to_thread(_ide_launch.launch_ide, str(directory))
        except Exception as err:  # noqa: BLE001
            raise ProvisioningError(
                f"{_ide.ide_name()} launch failed for story {story.id}: {err}"
            )

    async def _install_precommit_log_wrapper(
        self, story: Ticket, directory: Path
    ) -> None:
        script = directory / "auto_fix_precommit_hook.py"
        if not script.is_file():
            _logger.info(
                "No auto_fix_precommit_hook.py at %s; skipping log wrapper install for story %s",
                script,
                story.id,
            )
            return
        if await asyncio.to_thread(_script_waits_for_approval, script, story):
            return
        _logger.info("Installing pre-commit log wrapper for story %s", story.id)
        rc, _, stderr = await self._run(
            "uv",
            "run",
            "python",
            script.name,
            cwd=str(directory),
            timeout=_NETWORK_GIT_TIMEOUT,  # uv may resolve/download packages
        )
        if rc != 0:
            msg = stderr.decode(errors="replace").strip()
            _logger.warning(
                "auto_fix_precommit_hook.py failed for story %s (continuing): %s",
                story.id,
                msg,
            )
