import unittest

from scripts.enterprise.native import completion_channel, reconcile_step, workflow_plan

SCOPE = dict(workspace="11111111-1111-1111-1111-111111111111",
             project="22222222-2222-2222-2222-222222222222",
             parent="33333333-3333-3333-3333-333333333333")
SHA = "a" * 40
DOC = "b" * 64
QA = "c" * 64


def readback(stage_name="functional-test", **values):
    facts = dict(ownership="native", issueRef="PILOT-20", revision=1, intent="development",
                 risk="low", scope=["frontend"], roleProfile="pilot")
    stage = next(x for x in workflow_plan(facts)["stages"] if x["stage"] == stage_name)
    return dict(facts=facts, stage=stage_name, attempt=0, readbackComplete=True, unknownWrite=False,
                nativeScope=SCOPE, passedDependencies=stage["requires"], candidateSha=SHA,
                expectedActorId=stage["role"], excludedActors=["developer"], children=[],
                stageOwnership=dict(scope=SCOPE, currentRun="leader-1", writerRuns=["leader-1"],
                                    exclusiveWriterEvidence="in-place-lock", advancedActionKeys=[]),
                **values)


def completion(**changes):
    result = dict(scope=SCOPE, version="0.13.0", verifiedVersion="0.13.0", nativeSupported=True,
                  evidenceRef="native-finished-child-run", matchingCompatibilityRules=0)
    result.update(changes)
    return result


class NativeCompletion(unittest.TestCase):
    def test_verified_native_never_arms_a_second_wakeup(self):
        proof = completion(compatibilityVerified=True, compatibilityAuthorized=True)
        self.assertEqual(completion_channel(SCOPE, proof), {"channel": "native", "action": "reuse-native"})
        proof["matchingCompatibilityRules"] = 1
        self.assertEqual(completion_channel(SCOPE, proof)["reason"], "duplicate-completion-channel")
        result = reconcile_step(readback(completionCapability=proof))
        self.assertEqual(result["action"], "pause")

    def test_missing_native_reuses_only_verified_authorized_compatibility(self):
        proof = completion(nativeSupported=False, reason="unsupported", compatibilityVerified=True,
                           compatibilityAuthorized=True)
        self.assertEqual(completion_channel(SCOPE, proof)["action"], "arm-compatible")
        proof["matchingCompatibilityRules"] = 1
        self.assertEqual(completion_channel(SCOPE, proof)["action"], "reuse-compatible")
        for change in ({"reason": "permission_denied"}, {"nativeSupported": True},
                       {"compatibilityAuthorized": False}, {"version": "0.14.0"},
                       {"evidenceRef": ""}, {"scope": {}}, {"matchingCompatibilityRules": 2}):
            with self.subTest(change=change):
                self.assertEqual(completion_channel(SCOPE, proof | change)["channel"], "unavailable")


class NativeStageAdvance(unittest.TestCase):
    def test_duplicate_completion_across_runs_and_root_revision(self):
        row = readback()
        key = reconcile_step(row)["actionKey"]
        row["stageOwnership"]["writerRuns"].append("leader-2")
        self.assertEqual(reconcile_step(row)["reason"], "stage-writer-contention")
        row["stageOwnership"]["writerRuns"] = ["leader-1"]
        self.assertEqual(reconcile_step(row)["action"], "create-or-run-local")
        row["stageOwnership"].update(currentRun="leader-2", writerRuns=["leader-2"], advancedActionKeys=[key])
        row["facts"]["revision"] = 2
        self.assertEqual(reconcile_step(row)["action"], "noop")
        row["unknownWrite"] = True
        self.assertEqual(reconcile_step(row)["reason"], "uncertain-platform-state")
        row.update(unknownWrite=False, candidateSha="d" * 40)
        self.assertEqual(reconcile_step(row)["action"], "create-or-run-local")

    def test_reserved_and_running_stage_are_reused(self):
        row = readback()
        child = dict(stage=row["stage"], childId="existing", role="reviewer", actorId="reviewer",
                     issueRef="PILOT-20", state="backlog", activeRuns=[])
        row["children"].append(child)
        self.assertEqual(reconcile_step(row)["action"], "bind-existing-child")
        child.update(state="open", candidateSha=SHA, activeRuns=["qa-run"])
        self.assertEqual(reconcile_step(row)["reason"], "owned-run-active")
        child.update(activeRuns=[], terminal="authentication_required", retries=0, previousRunEnded=True)
        self.assertEqual(reconcile_step(row)["reason"], "operator-authentication")
        row["authenticationRestored"] = True
        self.assertEqual(reconcile_step(row)["action"], "retry-same-child")

    def test_duplicate_verified_rework_uses_same_candidate_phase(self):
        row = readback()
        key = reconcile_step(row)["actionKey"]
        child = dict(actionKey=key, issueRef="PILOT-20", role="reviewer", actorId="reviewer",
                     candidateSha=SHA, activeRuns=[], terminal="defect", ownerStage="implement-developer",
                     state="done", evidenceRef="QA-issue-receipt")
        row["children"].append(child)
        self.assertEqual(reconcile_step(row)["action"], "rework")
        row["stageOwnership"]["advancedActionKeys"] = [key]
        row["attempt"] = 1
        self.assertEqual(reconcile_step(row)["action"], "noop")

    def test_review_revision_reuses_qa_but_requires_new_document_receipt(self):
        row = readback("document-review", documentDigest=DOC, qaEvidenceDigest=QA)
        first = reconcile_step(row)
        child = dict(actionKey=first["actionKey"], issueRef="PILOT-20", role="reviewer", actorId="reviewer",
                     candidateSha=SHA, activeRuns=[], terminal="passed", state="done", evidenceRef="review-1",
                     stage="document-review", documentDigest=DOC, qaEvidenceDigest=QA)
        row["children"].append(child)
        self.assertEqual(reconcile_step(row)["action"], "advance")
        row["documentDigest"] = "d" * 64
        self.assertEqual(reconcile_step(row)["action"], "create-or-run-local")
        self.assertNotEqual(reconcile_step(row)["actionKey"], first["actionKey"])

    def test_publish_requires_same_sha_document_qa_and_independent_reviewer(self):
        receipt = dict(candidateSha=SHA, documentDigest=DOC, qaEvidenceDigest=QA, reviewerId="reviewer",
                       runId="review-run", evidenceRef="review-comment", outcome="passed")
        row = readback("handover", documentDigest=DOC, qaEvidenceDigest=QA, documentReview=receipt,
                       documentAuthorId="leader", documentReviewerId="reviewer")
        self.assertEqual(reconcile_step(row)["action"], "create-or-run-local")
        for change in ({"documentDigest": "d" * 64}, {"candidateSha": "b" * 40},
                       {"qaEvidenceDigest": "f" * 64}, {"documentAuthorId": "reviewer"}):
            with self.subTest(change=change):
                self.assertEqual(reconcile_step(row | change)["reason"], "final-document-review-unverified")
