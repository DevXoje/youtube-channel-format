# 0002. Agent signature verification moves to the format library

Status: accepted (issue #6, part of #1). Ports life-os
[ADR-0006](https://github.com/DevXoje/life-os/blob/develop/docs/decisions/0006-agent-signature-trust.md)
and the fixes of life-os PR #70. The trust model is **unchanged**; only the
owner of the code, the command name and the key file path change.

Superseded in part by [ADR-0006](0006-unsigned-approvals.md): the signature
check is off unless at least one pin is given; with pins, this ADR applies
unchanged.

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
   `--pin` (repeatable) or `CHANNEL_FORMAT_SIGNER_PINS`, both split on
   commas or whitespace (#11).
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

## Follow-ups from the #10 security verification (issue #11)

Decided by the owner: fix all three.

1. **Clone `.git/config`**: Git cannot skip repo-local config, but `-c` wins
   over it (and over its `include`/`includeIf` files), so `verify-commit`
   always runs with `gpg.ssh.program=ssh-keygen` and an empty
   `gpg.ssh.revocationFile`, next to the forced `gpg.format` and
   `gpg.ssh.allowedSignersFile`. Only SSH signatures count: `gpg.program`,
   `gpg.openpgp.program` and `gpg.x509.program` are forced to `false`, so a
   PGP or x509 signature never verifies, whatever program the clone names
   (follow-up of the #14 security verification). The rest of the clone's local config is
   trusted: only the clone owner writes it; a push cannot.
2. **`--pin`**: every `--pin` value is split on commas or whitespace, like
   `CHANNEL_FORMAT_SIGNER_PINS`. Fingerprints contain neither, so trust is not
   widened. Given `--pin` flags still replace the variable, even if empty.
3. **Legacy file next to the new one**: only the new path is read; the
   problem `.lifeos/allowed_signers is ignored; delete it (ADR-0002
   migration)` is reported, also when it is a broken symlink. A pinned key
   found only in the legacy file is never used.

Regression tests: `tests/test_verify.py::test_i11_*`.

## Amendment: unreadable history (issue #23, ADR-0004)

A trusted commit whose first parent has an unreadable `approvals.yaml`
introduces no records: an unreadable parent breaks the chain, so content an
unsigned commit introduced while the file was broken never counts, even after
a signed repair. Owner records added in the repairing commit must be signed
again in a later commit. The same break applies when the parent's file is
missing after earlier signed records, and a merge commit never introduces
records (ADR-0004, extension).
