"""Structural checks for inactive n8n workflow exports."""

import json
import re
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / "n8n" / "workflows"
EXPECTED_LABELS = {
    "Ideas",
    "Refining",
    "Ready for approval",
    "Approved",
    "Building",
    "Waiting for you",
    "Stuck",
    "Your QA",
    "Done",
}
SECRET_VALUE = re.compile(
    r"(?i)(gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"sk-[A-Za-z0-9]{20,}|Bearer\s+[A-Za-z0-9._~+/-]{20,})"
)


class WorkflowContractTests(unittest.TestCase):
    def workflow_files(self):
        return sorted(WORKFLOWS.rglob("*.json"))

    def test_item_accessors_are_called_in_every_export(self):
        for path in self.workflow_files():
            workflow = json.loads(path.read_text(encoding="utf-8"))
            for node in workflow["nodes"]:
                with self.subTest(path=path.name, node=node["name"]):
                    self.assertNotRegex(json.dumps(node["parameters"]),
                                        r"\.(?:first|last|all)\s*(?:\?\.|\.)\s*(?:json|binary)\b")

    def test_workflow_exports_exist(self):
        self.assertTrue(
            self.workflow_files(),
            "Expected inactive workflow exports under n8n/workflows",
        )

    def test_exports_are_valid_inactive_workflows_with_unique_node_ids(self):
        workflow_ids = []
        for path in self.workflow_files():
            with self.subTest(path=path.relative_to(ROOT)):
                workflow = json.loads(path.read_text(encoding="utf-8"))
                self.assertIs(workflow.get("active"), False)
                workflow_ids.append(workflow.get("id"))
                nodes = workflow.get("nodes")
                self.assertIsInstance(nodes, list)
                self.assertTrue(nodes)
                ids = [node.get("id") for node in nodes]
                self.assertTrue(all(ids))
                self.assertEqual(len(ids), len(set(ids)))
                names = {node.get("name") for node in nodes}
                edges = workflow.get("connections", {})
                for source, groups in edges.items():
                    self.assertIn(source, names)
                    for ports in groups.values():
                        for connections in ports:
                            for edge in connections:
                                self.assertIn(edge.get("node"), names)
        self.assertTrue(all(workflow_ids))
        self.assertEqual(len(workflow_ids), len(set(workflow_ids)))

    def test_full_state_vocabulary_is_present_in_exports(self):
        exported = "\n".join(path.read_text(encoding="utf-8") for path in self.workflow_files())
        missing = {label for label in EXPECTED_LABELS if label not in exported}
        self.assertFalse(missing, f"State labels absent from workflow exports: {sorted(missing)}")

    def test_github_requests_use_app_credentials(self):
        for path in self.workflow_files():
            workflow = json.loads(path.read_text(encoding="utf-8"))
            for node in workflow["nodes"]:
                params = node["parameters"]
                if "api.github.com/" in params.get("url", ""):
                    with self.subTest(workflow=path.name, node=node["name"]):
                        self.assertEqual(params.get("authentication"), "predefinedCredentialType")
                        self.assertEqual(params.get("nodeCredentialType"), "githubAppApi")
                        self.assertNotIn("credentials", node)

    def test_workflow_exports_contain_no_secret_values(self):
        for path in self.workflow_files():
            with self.subTest(path=path.relative_to(ROOT)):
                content = path.read_text(encoding="utf-8")
                self.assertIsNone(SECRET_VALUE.search(content))

    def test_basic_a_workflow_files_cover_the_required_flows(self):
        names = {path.name for path in self.workflow_files()}
        self.assertTrue({"01-refine-issues.json", "02-manual-dispatch.json", "03-track-pr-and-issue.json"} <= names)
        contents = "\n".join(path.read_text(encoding="utf-8") for path in self.workflow_files())
        for required in ("scheduleTrigger", "Ready for approval", "Approved", "Your QA", "Done", "issue-"):
            self.assertIn(required, contents)

    def test_refinement_sources(self):
        subprocess.run(["node", str(Path(__file__).with_name("research.cjs"))], check=True)

    def test_refinement_checks_author_and_never_approves(self):
        workflow = json.loads((WORKFLOWS / "01-refine-issues.json").read_text(encoding="utf-8"))
        code = "\n".join(node.get("parameters", {}).get("jsCode", "") for node in workflow["nodes"])
        self.assertIn("FACTORY_GITHUB_AUTHOR", code)
        self.assertIn("user?.login", code)
        self.assertIn("Ready for approval", json.dumps(workflow))
        self.assertNotIn('"Approved"', json.dumps(workflow))
        self.assertIn("examples/factory/refinement-prompt.md", json.dumps(workflow))
        auth_node = next(n for n in workflow["nodes"] if n["name"] == "Refine with one bounded AI step")
        self.assertEqual(auth_node["parameters"].get("authentication"), "genericCredentialType")
        self.assertEqual(auth_node["parameters"].get("genericAuthType"), "httpHeaderAuth")
        self.assertIn("max_output_tokens:2000", auth_node["parameters"].get("jsonBody", ""))

    def test_dispatch_verifies_label_actor_and_uses_issue_branch(self):
        workflow = json.loads((WORKFLOWS / "02-manual-dispatch.json").read_text(encoding="utf-8"))
        payload = json.dumps(workflow)
        self.assertIn("FACTORY_GITHUB_AUTHOR", payload)
        self.assertIn("issue-", payload)
        self.assertIn("latest.actor?.login", payload)
        self.assertIn("Building", payload)

    def test_tracker_labels_qa_and_done_without_merging(self):
        workflow = json.loads((WORKFLOWS / "03-track-pr-and-issue.json").read_text(encoding="utf-8"))
        payload = json.dumps(workflow)
        self.assertIn("Your QA", payload)
        self.assertIn("Done", payload)
        self.assertIn("merged", payload)
        self.assertNotIn("/merge", payload)
        self.assertNotIn('"method":"PUT"', payload)
        qa_code = next(n["parameters"].get("jsCode", "") for n in workflow["nodes"] if n["name"] == "Prepare Your QA state")
        self.assertIn("issue.state!=='open'", qa_code)

    def test_basic_b_dispatch_uses_authenticated_runner_and_human_approval(self):
        path = WORKFLOWS / "basic-b" / "04-runner-dispatch.json"
        workflow = json.loads(path.read_text(encoding="utf-8"))
        payload = json.dumps(workflow)
        self.assertIs(workflow.get("active"), False)
        self.assertIn("/v1/tasks", payload)
        self.assertIn("/resume", payload)
        self.assertIn("host.docker.internal", payload)
        self.assertIn("Idempotency-Key", payload)
        self.assertIn("genericAuthType", payload)
        self.assertIn("httpHeaderAuth", payload)
        self.assertIn("latest.actor?.login", payload)
        self.assertIn("Waiting for you", payload)
        self.assertIn("approvalEventId", payload)

    def test_failure_publication_requires_label_readback_before_comment(self):
        workflow = json.loads((WORKFLOWS / "basic-b" / "05-collect-runner-results.json").read_text(encoding="utf-8"))
        links = workflow["connections"]
        nodes = {n["name"]: n["parameters"] for n in workflow["nodes"]}
        def targets(name):
            return [edge["node"] for output in links[name]["main"] for edge in output]

        self.assertEqual(targets("Stuck label missing?"), ["Set Stuck state", "Read back Stuck label"])
        self.assertEqual(targets("Set Stuck state"), ["Read back Stuck label"])
        self.assertEqual(nodes["Read back Stuck label"]["method"], "GET")
        self.assertEqual(targets("Read back Stuck label"), ["Confirm visible failure state"])
        self.assertEqual(targets("Confirm visible failure state"), ["Post stuck reason and actual logs"])
        self.assertEqual(targets("Post stuck reason and actual logs"), ["Mark stuck result handled"])

    def test_basic_b_collector_handles_question_done_stuck_and_pr_creation(self):
        path = WORKFLOWS / "basic-b" / "05-collect-runner-results.json"
        workflow = json.loads(path.read_text(encoding="utf-8"))
        payload = json.dumps(workflow)
        self.assertIs(workflow.get("active"), False)
        for required in ("/v1/results", "question", "done", "stuck", "Waiting for you", "Your QA", "Stuck", "test_output", "/pulls"):
            self.assertIn(required, payload)
        self.assertNotIn("/merge", payload)
        self.assertIn("/v1/results?pending=1", payload)
        self.assertIn("/v1/results/ack", payload)
        self.assertIn(":question:${result.question_id}", payload)


if __name__ == "__main__":
    unittest.main()
