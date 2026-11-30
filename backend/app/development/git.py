"""Fixed Git operations on owned repositories; no shells, hooks, remotes or pushes."""

import os
import re
import subprocess


class Git:
    def __init__(self, workspace):
        self.workspace = workspace

    def run(self, user_id, project_id, args):
        root = self.workspace.project_root(user_id, project_id)
        hooks = self.workspace.root / ".disabled-hooks"
        hooks.mkdir(parents=True, exist_ok=True)
        environment = {
            **os.environ,
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_ALLOW_PROTOCOL": "file",
            "GIT_OPTIONAL_LOCKS": "0",
        }
        command = [
            "git",
            "-c",
            "core.hooksPath=" + str(hooks.resolve()),
            "-c",
            "core.fsmonitor=false",
            "-c",
            "core.autocrlf=false",
            "-c",
            "credential.helper=",
            "-c",
            "user.name=PAIS Local",
            "-c",
            "user.email=pais@localhost",
            *args,
        ]
        result = subprocess.run(
            command, cwd=root, env=environment, capture_output=True, timeout=15, shell=False
        )
        if result.returncode:
            raise ValueError(
                "Git operation failed; repository may be uninitialized or have incompatible state"
            )
        return result.stdout[:64000].decode(errors="replace")

    def status(self, user_id, project_id):
        root = self.workspace.project_root(user_id, project_id)
        if not (root / ".git").is_dir():
            return {"initialized": False, "status": "", "diff": ""}
        return {
            "initialized": True,
            "status": self.run(user_id, project_id, ["status", "--short", "--branch"]),
            "diff": self.run(user_id, project_id, ["diff", "--no-ext-diff", "--no-textconv", "--", "."]),
        }

    def mutate(self, user_id, project_id, operation, branch=""):
        if operation == "initialize":
            output = self.run(user_id, project_id, ["init", "-b", "pais-work"])
        elif operation == "checkpoint":
            self.run(user_id, project_id, ["add", "--all"])
            output = self.run(
                user_id,
                project_id,
                [
                    "-c",
                    "commit.gpgsign=false",
                    "commit",
                    "--allow-empty",
                    "-m",
                    "PAIS approved workspace checkpoint",
                ],
            )
        elif operation == "branch":
            if not re.fullmatch(r"pais/[a-zA-Z0-9][a-zA-Z0-9/_-]{0,70}", branch):
                raise ValueError("Branches must be under pais/ and contain only safe name characters")
            output = self.run(user_id, project_id, ["switch", "-c", branch])
        else:
            raise ValueError("Unsupported Git operation")
        return {"operation": operation, "output": output, **self.status(user_id, project_id)}
