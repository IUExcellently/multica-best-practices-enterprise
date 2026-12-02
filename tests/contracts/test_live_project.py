import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from scripts.enterprise.contract import EnterpriseError, digest
from scripts.enterprise.live_fixture import prepare
from scripts.enterprise.live_project import git_association, project_context
from scripts.enterprise.live_verify import begin_tree, candidate_tree, snapshot_directory, verify
from scripts.enterprise.pilot import git


class LiveProjectTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.folder = Path(self.directory.name).resolve()
        self.repo = self.folder / "repo"
        self.config = prepare(self.repo)
        self.config.update(project=str(uuid4()), workspace=str(uuid4()), allowedPaths=["index.html"])
        self.url = "https://github.com/example/project.git"
        self.spec = {"id": str(uuid4()), "daemonId": str(uuid4()), "type": "local_directory",
                     "executionMode": "worktree"}
        self.config["projectResource"] = self.spec
        self.row = {"id": self.spec["id"], "project_id": self.config["project"],
                    "workspace_id": self.config["workspace"], "resource_type": "local_directory",
                    "resource_ref": {"local_path": str(self.repo), "daemon_id": self.spec["daemonId"],
                                     "execution_mode": "worktree"}}

    def with_remote(self):
        git(self.repo, "remote", "add", "origin", self.url)
        self.config["expectedRemotes"] = {"origin": "git@github.com:Example/Project.git"}

    def test_local_git_and_remote_with_worktree_branch_commit(self):
        self.assertEqual(project_context(self.config, [self.row])["resourceType"], "local-git")
        self.with_remote()
        tree = self.folder / "tree"
        git(self.repo, "worktree", "add", "--detach", str(tree))
        self.config.update(repo=str(tree), repositoryRoot=str(self.repo))
        context = project_context(self.config, [self.row])
        self.assertEqual(context["resourceType"], "local-git-with-remote")
        self.assertFalse(context["gitPush"])
        self.assertTrue(context["git"]["worktree"])
        begin_tree(self.config)
        git(tree, "switch", "--no-track", "-c", "enterprise-local-test")
        (tree / "index.html").write_text("<html>candidate</html>")
        git(tree, "add", "--", "index.html")
        git(tree, "commit", "-m", "candidate")
        sha = git(tree, "rev-parse", "HEAD")
        self.assertEqual(candidate_tree(self.config, sha, ["index.html"])[1], ["index.html"])
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), self.config["baseSha"])
        self.assertEqual(git(self.repo, "remote", "get-url", "origin"), self.url)

    def test_remote_owner_destination_and_project_are_independent(self):
        self.with_remote()
        with self.assertRaisesRegex(EnterpriseError, "作用域"):
            project_context(self.config, [{**self.row, "project_id": str(uuid4())}])
        self.row.update(resource_type="github_repo", resource_ref={"url": self.url})
        self.spec.update(type="github_repo", url=self.url)
        self.assertEqual(project_context(self.config, [self.row])["resourceType"], "github-repository")
        self.row["resource_ref"]["url"] = "https://github.com/example/other"
        with self.assertRaisesRegex(EnterpriseError, "同源|不符"):
            project_context(self.config, [self.row])
        git(self.repo, "remote", "set-url", "--push", "origin", "https://github.com/other/project")
        with self.assertRaisesRegex(EnterpriseError, "归属"):
            git_association(self.config)

    def test_rejects_foreign_worktree_and_config_include(self):
        different = self.folder / "other"
        prepare(different)
        tree = self.folder / "tree"
        git(different, "worktree", "add", "--detach", str(tree))
        with self.assertRaisesRegex(EnterpriseError, "不属于"):
            git_association({**self.config, "repo": str(tree), "repositoryRoot": str(self.repo)})
        git(self.repo, "config", "include.path", "/does-not-exist")
        with self.assertRaisesRegex(EnterpriseError, "固定初始化配置"):
            git_association(self.config)

    def test_plain_directory_uses_snapshot_and_rejects_unapproved_changes(self):
        plain = self.folder / "plain"
        plain.mkdir()
        (plain / "index.html").write_text("before")
        (plain / "other.txt").write_text("protected")
        self.config.update(repo=str(plain), baseSha=digest(snapshot_directory(plain)),
                           trustedAssertions={"present": {"path": "index.html", "containsOnce": ["after"]}})
        self.spec.update(executionMode="in_place", git=False)
        self.row["resource_ref"].update(local_path=str(plain), execution_mode="in_place")
        self.assertEqual(project_context(self.config, [self.row])["resourceType"], "local-directory")
        baseline = begin_tree(self.config)
        (plain / "index.html").write_text("after")
        package = {"directoryBaseline": baseline, "checks": ["present"],
                   "plan": {"allowedPaths": ["index.html"], "acceptance": [{"id": "present"}]}}
        result = verify(self.config, package, digest(snapshot_directory(plain)))
        self.assertTrue(result["passed"])
        self.assertEqual(result["versionKind"], "directory-digest")
        (plain / "other.txt").write_text("changed")
        with self.assertRaisesRegex(EnterpriseError, "未经批准"):
            verify(self.config, package, digest(snapshot_directory(plain)))

    def test_reuse_scopes_persistent_state_to_the_project(self):
        from scripts.enterprise.live_policy import scope
        from scripts.enterprise.storage import Store

        tenancy = {**self.config, "server": "https://multica.example.invalid"}
        left = Store(self.folder / "state", scope(tenancy), create=True)
        right = Store(self.folder / "state", scope({**tenancy, "project": str(uuid4())}), create=True)
        with left.transaction() as state:
            state["livePackages"] = {"package": {"evidence": "project-specific"}}
        self.assertNotEqual(left.path, right.path)
        self.assertNotIn("livePackages", right.read())

    def test_qoder_inherited_model_keeps_explicit_agent_approval(self):
        from scripts.enterprise.live_binding import approved_binding
        from scripts.enterprise.live_runtime import configured_model, runtime_family

        observed = {"runtime": runtime_family({"provider": "qodercli"}), "runtimeId": str(uuid4()),
                    "agentId": str(uuid4()), "model": configured_model({"runtime_id": str(uuid4())})}
        grant = {"roleAuthorizations": {"reviewer": {**observed, "provider": "qoder",
                 "accountRef": "approved-current-account", "daemonRef": "approved-daemon"}}}
        self.assertEqual(approved_binding(grant, "reviewer", observed), observed)
        self.assertIsNone(configured_model({"runtime_id": str(uuid4()), "runtime_config": {"model_override": "m"}}))

    def test_native_index_binds_workspace_run_and_candidate_worktree(self):
        import hashlib
        import json

        from scripts.enterprise.live_project import native_candidate_config

        self.with_remote()
        run = str(uuid4())
        root = self.folder / "daemon"
        checkout = root / "workspace" / "run" / "worktree"
        checkout.parent.mkdir(parents=True)
        git(self.repo, "worktree", "add", "--detach", str(checkout))
        key = hashlib.sha256((self.config["workspace"] + "\0" + run).encode()).hexdigest()[:32]
        record = root / ".task_roots" / key / "root.json"
        record.parent.mkdir(parents=True)
        entry = {"workspace_id": self.config["workspace"], "task_id": run, "relative_path": "workspace/run"}
        record.write_text(json.dumps(entry))
        self.config["nativeWorktree"] = {"provider": "multica-task-root-index", "workspacesRoot": str(root)}
        resolved = native_candidate_config(self.config, run)
        self.assertEqual(Path(resolved["repo"]), checkout)
        self.assertEqual(Path(resolved["repositoryRoot"]), self.repo)
        entry["task_id"] = str(uuid4())
        record.write_text(json.dumps(entry))
        with self.assertRaisesRegex(EnterpriseError, "不属于"):
            native_candidate_config(self.config, run)
