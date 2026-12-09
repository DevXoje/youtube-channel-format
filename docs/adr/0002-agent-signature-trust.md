# 0002. Agent signature verification moves to the format library

Status: accepted (issue #6, part of #1). Ports life-os
[ADR-0006](https://github.com/DevXoje/life-os/blob/develop/docs/decisions/0006-agent-signature-trust.md)
and the fixes of life-os PR #70. The trust model is **unchanged**; only the
owner of the code, the command name and the key file path change.

## Context

life-os ships `lifeos-verify-approvals` (`lifeos.channels.agent_verify`) and
`split_by_history` (`lifeos.channels.signing`) so agents can verify that an
approval in a channel repo was introduced by a commit signed with an
approver's key. Verification is part of the channel format, not of life-os:
any tool reading a channel repo needs it. The key file path
`.lifeos/allowed_signers` names one application.

## Decision

### 1. Path rename

The key file moves to **`.channel-format/allowed_signers`** at the channel
repo root. Same content and format as ADR-0006 §1: a Git allowed-signers file,
one line per approver public key; it is only a source of key blobs. The
directory `.channel-format/` is reserved by the format for format-level
metadata; `docs/spec-v1.md` documents it.

### 2. Trust model (unchanged from ADR-0006)

1. The file is a convenience copy, never the trust root. A key counts only if
   its SHA-256 fingerprint (`SHA256:…`) is pinned outside the channel repo:
   `--pin` (repeatable) or `CHANNEL_FORMAT_SIGNER_PINS` (comma or whitespace
   separated).
2. Keys used = keys in the file ∩ pins. Empty intersection (no file, no pins,
   every key unpinned) → no approval counts (fail closed). Unpinned keys are
   reported, never used.
3. Rebuilt allowed signers: every line given to `ssh-keygen` is rebuilt as
   `<principal> namespaces="git" <type> <base64>` from pinned blobs; principals,
   options and comments in the repo file are ignored.
4. Size limits: 64 KiB per file and 8 KiB per line, checked before parsing;
   over them no key is used and the reason is reported.
5. Second barrier: the fingerprint ssh reports for a good signature must itself
   be pinned, or the record does not count.
6. Records count only if introduced by a commit reachable from `HEAD` whose
   signature verifies offline (namespace `git`); removed records that were
   verified still count (`split_by_history`, ADR-0005 §4.4).

The principal becomes the app-neutral `channel-approver` (one constant,
`channel_format.verify.PRINCIPAL`; name chosen by the owner). Lines
in the repo file are read only for this principal (a pinned key under another
principal is not trusted, as in life-os), so the migration also renames it.

### 3. Command

`channel-format verify <repo> --video ID --pin SHA256:… [--pin …]` prints the
approvals in force as JSON, with the same output shape and exit codes as
`lifeos-verify-approvals`, plus the reported problems.

### 4. Migration for existing repos

1. In each channel repo the owner moves the file in one signed commit:
   `git mv .lifeos/allowed_signers .channel-format/allowed_signers` and
   replaces the principal `life-os` with `channel-approver` on each line. Keys
   are unchanged, so pins on agent PCs stay valid (fingerprints do not change).
2. The verifier reads **only** the new path. A repo still holding only
   `.lifeos/allowed_signers` fails closed (no approval counts) and the problem
   names the legacy path and this migration, so it is never silent and never
   fakes an approval.
3. Agents switch from `LIFEOS_AGENT_SIGNER_PINS` to
   `CHANNEL_FORMAT_SIGNER_PINS` (same values). The old variable is not read.
4. Removing the life-os copy of the code is DevXoje/life-os#73, out of scope.

## Consequences

- New reserved path `.channel-format/` in the spec; agents must not write it.
- A one-commit manual migration per existing channel repo; until done, agents
  using this library block (fail closed), they never advance on a bad key.
- Out of scope: how life-os signs approvals.

## Follow-ups from the #10 security verification (issue #11) — DRAFT, pending owner decision

Proposals only; nothing below is implemented until the owner decides.

1. **Clone `.git/config` is not neutralised** (e.g. `gpg.ssh.program`).
   - Proposal: **fix the signing-relevant keys, document the rest.** Git has
     no switch to skip repo-local config, but command-line `-c` wins over it,
     so `verify-commit` gets `gpg.ssh.program=ssh-keygen` and an empty
     `gpg.ssh.revocationFile` next to the settings it already forces. The rest
     of the local config is trusted: only the clone owner writes it, and a
     push cannot.
   - Why: a planted `gpg.ssh.program` could report any signature as good;
     cheap to close. Cost: ~3 lines + 1 regression test (fake program in
     `.git/config` must not make a record count).
2. **`--pin "A,B"` is not split.**
   - Proposal: **fix**: split `--pin` values like `CHANNEL_FORMAT_SIGNER_PINS`
     (comma or whitespace). Fingerprints never contain either, so trust is not
     widened; it removes a silent fail-closed surprise. Cost: 1 line in
     `cli.py` + 1 test, help text updated.
3. **Legacy `.lifeos/allowed_signers` ignored silently when the new file
   exists.**
   - Proposal: **fix**: report a problem ("`.lifeos/allowed_signers` is
     ignored; delete it") while still reading only the new path. No trust
     change. Cost: ~3 lines + 1 test.

Alternative for any of them: accept (no change), recorded here with the reason.
