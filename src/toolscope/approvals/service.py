"""Approval state machine. Approvals are bound to the exact (tool, version, args) via a SHA-256 action hash.

States: PREPARED -> AWAITING_APPROVAL -> APPROVED -> EXECUTING -> EXECUTED | FAILED
                                     -> REJECTED
                                     -> EXPIRED (before decision, or approved-but-not-executed past TTL)
Every transition is an atomic compare-and-set in the database, so a replayed or concurrent approve/execute
cannot run an action twice.
"""
from __future__ import annotations

import hashlib
import json
from datetime import timedelta

from ..storage.db import Repository, _aware
from ..utils.clock import Clock
from ..utils.ids import new_id

PREPARED, AWAITING, APPROVED, REJECTED = "PREPARED", "AWAITING_APPROVAL", "APPROVED", "REJECTED"
EXECUTING, EXECUTED, FAILED, EXPIRED = "EXECUTING", "EXECUTED", "FAILED", "EXPIRED"
TERMINAL = {REJECTED, EXECUTED, FAILED, EXPIRED}


class ApprovalError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def action_hash(tool: str, version: str, args: dict) -> str:
    blob = json.dumps({"tool": tool, "version": version, "args": args}, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(blob).hexdigest()


class ApprovalService:
    def __init__(self, repo: Repository, clock: Clock | None = None, ttl_seconds: int = 900):
        self.repo, self.clock, self.ttl = repo, clock or Clock(), ttl_seconds

    def _log(self, aid: str, event: str, **kw) -> None:
        self.repo.append_history(aid, {"ts": self.clock.now().isoformat(), "event": event, **kw})

    def create(self, run_id: str, call_id: str, tool: str, version: str, args: dict) -> dict:
        now = self.clock.now()
        aid = new_id("apr")
        self.repo.add_approval({
            "id": aid, "run_id": run_id, "state": PREPARED, "tool": tool, "tool_version": version, "call_id": call_id,
            "action": {"tool": tool, "version": version, "args": args}, "action_hash": action_hash(tool, version, args),
            "created_at": now, "expires_at": now + timedelta(seconds=self.ttl), "decision": None, "result": None, "history": [],
        })
        self._log(aid, "prepared")
        self.repo.cas_approval(aid, (PREPARED,), AWAITING)
        self._log(aid, "awaiting_approval")
        return self.repo.get_approval(aid)

    def _expire_if_needed(self, ap: dict) -> dict:
        if ap["state"] in (AWAITING, APPROVED) and self.clock.now() > _aware(ap["expires_at"]):
            if self.repo.cas_approval(ap["id"], (AWAITING, APPROVED), EXPIRED):
                self._log(ap["id"], "expired")
            return self.repo.get_approval(ap["id"])
        return ap

    def get(self, approval_id: str) -> dict:
        ap = self.repo.get_approval(approval_id)
        if not ap:
            raise ApprovalError("NOT_FOUND", "approval not found")
        return self._expire_if_needed(ap)

    def decide(self, approval_id: str, decision: str, presented_hash: str, actor: str, reason: str | None = None) -> dict:
        if decision not in ("approve", "reject"):
            raise ApprovalError("INVALID_DECISION", "decision must be 'approve' or 'reject'")
        ap = self.get(approval_id)
        if ap["state"] == EXPIRED:
            raise ApprovalError("EXPIRED", "approval request has expired")
        if ap["state"] != AWAITING:
            raise ApprovalError("INVALID_STATE", f"approval is {ap['state']}; decision already recorded or request closed")
        if presented_hash != ap["action_hash"]:
            raise ApprovalError("HASH_MISMATCH", "decision does not match the exact pending action (parameters differ)")
        # re-verify stored action has not been tampered with
        a = ap["action"]
        if action_hash(a["tool"], a["version"], a["args"]) != ap["action_hash"]:
            raise ApprovalError("TAMPERED", "stored action no longer matches its hash")
        new_state = APPROVED if decision == "approve" else REJECTED
        rec = {"decision": decision, "actor": actor, "reason": reason, "decided_at": self.clock.now().isoformat(), "approved_hash": presented_hash}
        if not self.repo.cas_approval(approval_id, (AWAITING,), new_state, decision=rec):
            raise ApprovalError("INVALID_STATE", "approval was already decided")
        self._log(approval_id, decision, actor=actor)
        return self.repo.get_approval(approval_id)

    def begin_execution(self, approval_id: str) -> dict:
        """APPROVED -> EXECUTING exactly once. Returns the stored action to execute."""
        ap = self.get(approval_id)
        if ap["state"] != APPROVED:
            raise ApprovalError("NOT_APPROVED", f"cannot execute: approval is {ap['state']}")
        a = ap["action"]
        h = action_hash(a["tool"], a["version"], a["args"])
        if h != ap["action_hash"] or h != (ap["decision"] or {}).get("approved_hash"):
            raise ApprovalError("TAMPERED", "action does not match the approved hash")
        if not self.repo.cas_approval(approval_id, (APPROVED,), EXECUTING):
            raise ApprovalError("DUPLICATE_EXECUTION", "action already executing or executed")
        self._log(approval_id, "executing")
        return ap

    def finish(self, approval_id: str, ok: bool, result: dict) -> dict:
        self.repo.cas_approval(approval_id, (EXECUTING,), EXECUTED if ok else FAILED, result=result)
        self._log(approval_id, "executed" if ok else "failed")
        return self.repo.get_approval(approval_id)
