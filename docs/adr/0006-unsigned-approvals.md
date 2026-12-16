# 0006. Approval signature check off by default

Status: accepted (owner decision from life-os: "Apagar la firma por ahora").
Supersedes, in [ADR-0002](0002-agent-signature-trust.md), §2.2 "no pins → no
approval counts" and the requirement of `.channel-format/allowed_signers`;
also the "no pins → every manual check pending" rule of
[ADR-0003](0003-manual-media-checks.md). Revisit after the first published
video.

## Context

ADR-0002 made every approval count only if a commit signed with a pinned SSH
key introduced it, and failed closed without pins or keys. A channel has 2-5
trusted collaborators, and ADR-0002 itself notes that a collaborator controls
the agent's configuration (pins, environment), so the signature does not
protect against them. Meanwhile every new channel needs a key file, every
agent needs pins and every approval needs a signing setup in life-os before the
first video can move. The owner judged this not Lean ("esto está aportando
valor?") and chose to turn the signature off for now.

## Decision

1. **Off by default.** `verify_approvals(clone, video, pins)` and
   `channel-format verify`/`check` with no pin (no `--pin`, empty or unset
   `CHANNEL_FORMAT_SIGNER_PINS`, or only blank values) do not check
   signatures: every record that a commit reachable from `HEAD` introduced
   counts. `.channel-format/allowed_signers` is not read and a channel repo
   needs none.
2. **Everything else is unchanged.** `approvals.yaml` structure, ids,
   `format: 1`, binding and expiry, rejections and `return_to`, the history
   rules of `split_by_history` (ADR-0004: unreadable or deleted parents break
   the chain, merges never introduce records, removed records still count) and
   "a record in the working tree but in no commit does not count" all apply.
   The trust test is simply "any commit" instead of "a commit signed with a
   pinned key".
3. **Opt-in stays.** At least one pin turns the check on with the exact
   ADR-0002 behavior (fail closed without a pinned key in the file). The switch
   is the pin alone, not the key file: pins live outside the channel repo,
   while an agent can push or delete `.channel-format/allowed_signers`, so the
   file must never decide whether signatures are checked.
4. **Visible mode.** `channel-format verify` prints `"signature_check": false`
   or `true`, so a client can show which mode it relies on.
5. **Code kept, not removed.** The signed path is a few dozen lines with its
   security regression tests (ADR-0002 follow-ups, #11, #23). Keeping it behind
   the pin is a smaller change than deleting it and re-adding it when this
   decision is revisited.

## Consequences

- Any collaborator (or agent) who can commit to the channel repo can write an
  approval that counts. Accepted: the collaborators are trusted and already
  control the agent configuration.
- Agents accept unsigned approvals: `AGENT_RULES` says "a valid, non-expired
  approval".
- life-os can write `approvals.yaml` without signing; it must adopt a library
  commit that contains this ADR.
- The channel template no longer asks for `.channel-format/allowed_signers`.
- Package version: a breaking change, released by release-please
  (`docs/releases.md`); the phase contract (`CONTRACT_VERSION` 4) and the file
  `format` (1) do not change, since no check, phase or file layout changes.
