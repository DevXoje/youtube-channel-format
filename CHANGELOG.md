# Changelog

## [0.2.0](https://github.com/DevXoje/youtube-channel-format/compare/youtube-channel-format-v0.1.0...youtube-channel-format-v0.2.0) (2026-12-11)


### Features

* agent signature verification ([0d7455c](https://github.com/DevXoje/youtube-channel-format/commit/0d7455c8ab38067e50ac04b208e0a3f3ec10a4a1))
* **checks:** contract v3 deliverable formats and format checks ([#15](https://github.com/DevXoje/youtube-channel-format/issues/15)) ([2f9c7b0](https://github.com/DevXoje/youtube-channel-format/commit/2f9c7b02658edc0fb3dd1306998b2063bdb082d6))
* **checks:** executable phase checks and channel-format check ([d22dc1d](https://github.com/DevXoje/youtube-channel-format/commit/d22dc1dc4becaac5864ca50520703acb5b929aca))
* **checks:** fail claims_cited and music_licensed when empty ([#15](https://github.com/DevXoje/youtube-channel-format/issues/15)) ([0a33593](https://github.com/DevXoje/youtube-channel-format/commit/0a335931fae51ffe08bdad8985a4c583790bbe65))
* **contract:** make contract v4 opt-in per channel with channel.yaml contract ([fd9dd03](https://github.com/DevXoje/youtube-channel-format/commit/fd9dd037142947beb04a52f8b5ef9e8a878c29be)), closes [#32](https://github.com/DevXoje/youtube-channel-format/issues/32)
* **contract:** move the phase contract into the format ([ba43c49](https://github.com/DevXoje/youtube-channel-format/commit/ba43c49a65cda205a9708cf7f2b64511f0a84dee))
* **contract:** phase contract v4 for the storyboard (storyboard.json and panel images) ([3ad4403](https://github.com/DevXoje/youtube-channel-format/commit/3ad44035b63b743ad738b3bb0617da07cbff2648))
* **contract:** phase contract v4 storyboard panels, images and duration check ([0c774a2](https://github.com/DevXoje/youtube-channel-format/commit/0c774a2f99c318440630b090a5e64663cf737077)), closes [#32](https://github.com/DevXoje/youtube-channel-format/issues/32)
* declare format: 1 in every file and cap prefix at 8 chars ([65312cf](https://github.com/DevXoje/youtube-channel-format/commit/65312cfb1155f101a3c7b5d4cf25b33b20d30cb1))
* deliverable formats and contract v3 for phase checks ([a1748e6](https://github.com/DevXoje/youtube-channel-format/commit/a1748e6c2f45934b6ab2975455b828570e304d7b))
* executable phase checks ([b4a5ab3](https://github.com/DevXoje/youtube-channel-format/commit/b4a5ab3d0ab5c8900c6681c21bae49ebb6e43bba))
* format spec v1 and channel repo reader ([7049e69](https://github.com/DevXoje/youtube-channel-format/commit/7049e691f278f3a2eca4e43048c2df88fc1de040))
* format spec v1 and channel repo reader ([adfe5d6](https://github.com/DevXoje/youtube-channel-format/commit/adfe5d6f002c804393628267d515bf241e76139e))
* manual media checks recorded in signed approvals ([4b275aa](https://github.com/DevXoje/youtube-channel-format/commit/4b275aa5e6aabe47c065345c5512859e98abd9b3))
* manual media checks recorded in signed approvals ([#20](https://github.com/DevXoje/youtube-channel-format/issues/20)) ([6b0d672](https://github.com/DevXoje/youtube-channel-format/commit/6b0d6720234619adcf281706c56038690548282f))
* phase contract, prompt templates and channel template ([e85e590](https://github.com/DevXoje/youtube-channel-format/commit/e85e590e0aa4bfd3575e4a94f18262c493ef754a))
* **prompts:** one agent-agnostic prompt per phase ([1a20ea0](https://github.com/DevXoje/youtube-channel-format/commit/1a20ea03fe966d9ab145cf31a315f5d7b80850f5))
* **prompts:** prompt templates, rework prompt, agent rules and channel template ([2e5d01b](https://github.com/DevXoje/youtube-channel-format/commit/2e5d01bf4ea9be607f8f35ceaa0c2f248975bb15))
* signed rejection reason in approvals.yaml for the rework prompt ([3440dc7](https://github.com/DevXoje/youtube-channel-format/commit/3440dc7d2e7363acd02acde7d2653542f338c12c))
* signed rejection reason in approvals.yaml for the rework prompt ([0606025](https://github.com/DevXoje/youtube-channel-format/commit/060602571526418660b1f574b6c2de19e29520e9)), closes [#28](https://github.com/DevXoje/youtube-channel-format/issues/28)
* **validate:** channel-format validate conformance checker ([d33bcac](https://github.com/DevXoje/youtube-channel-format/commit/d33bcac62f4aa8e97dfea1da9e459225b55c65b2)), closes [#7](https://github.com/DevXoje/youtube-channel-format/issues/7)
* **validate:** conformance validator ([82cf1fc](https://github.com/DevXoje/youtube-channel-format/commit/82cf1fc1b57511ce7e1f38648fe302931b0f447f))
* **verify:** verify approval signatures against pinned keys ([a7f3235](https://github.com/DevXoje/youtube-channel-format/commit/a7f3235b30fec5b9f0d1a93585958201d8a8ec27))


### Bug Fixes

* **check:** only videos/&lt;id&gt;/approvals.yaml issues mark a video unreadable ([#23](https://github.com/DevXoje/youtube-channel-format/issues/23)) ([32a3583](https://github.com/DevXoje/youtube-channel-format/commit/32a3583c99aa245152138983311c869f82f89523))
* **checks:** keep scene narration paths inside the video folder ([#15](https://github.com/DevXoje/youtube-channel-format/issues/15)) ([d246d64](https://github.com/DevXoje/youtube-channel-format/commit/d246d642d06e9e30b8b50b92fc673b121621aad0))
* **contract:** pending fails submit without a gate; add security regression tests ([#20](https://github.com/DevXoje/youtube-channel-format/issues/20)) ([8dcbcef](https://github.com/DevXoje/youtube-channel-format/commit/8dcbcef4ca961f8bf4378269a96acafe7bc9912b))
* **contract:** refuse symlinks and huge durations in storyboard.json reads ([1db264c](https://github.com/DevXoje/youtube-channel-format/commit/1db264cade51543c8919265856638a37079e5a91)), closes [#32](https://github.com/DevXoje/youtube-channel-format/issues/32)
* **files:** require exact, regular deliverable files for checks and binding ([b12ba4e](https://github.com/DevXoje/youtube-channel-format/commit/b12ba4e7a3f0936c04666ac67ffbb68e42db1206)), closes [#32](https://github.com/DevXoje/youtube-channel-format/issues/32)
* keep reasonless rejections readable in check; harden reason ([295abd8](https://github.com/DevXoje/youtube-channel-format/commit/295abd8b516f9d3f8e59ea6b46494ae004aef2e3)), closes [#28](https://github.com/DevXoje/youtube-channel-format/issues/28)
* **packaging:** ship py.typed so consumers get types ([ffc1ac4](https://github.com/DevXoje/youtube-channel-format/commit/ffc1ac4b7ff78ceb27b0c88082769e3e9a136b50))
* **packaging:** ship py.typed so consumers get types ([f6b25a7](https://github.com/DevXoje/youtube-channel-format/commit/f6b25a7400bc3c58817cc4a7623c69f3bca16ec6))
* **repo:** count contract only in a regular, exactly named channel.yaml ([04b6def](https://github.com/DevXoje/youtube-channel-format/commit/04b6def7fbd0d74c924696d97a907e9d46f26211)), closes [#32](https://github.com/DevXoje/youtube-channel-format/issues/32)
* **verify:** accept only SSH signatures and report a broken legacy symlink ([cd4387c](https://github.com/DevXoje/youtube-channel-format/commit/cd4387c52edcafed787b1abf24b9f5d6374015ed))
* **verify:** bind each phase's read files and video.yaml to its approval ([3d97493](https://github.com/DevXoje/youtube-channel-format/commit/3d97493522140d8ed12b3ae3e572b1568e917d4c)), closes [#32](https://github.com/DevXoje/youtube-channel-format/issues/32)
* **verify:** bind v4 storyboard approvals once any channel.yaml declared v4 ([1daac84](https://github.com/DevXoje/youtube-channel-format/commit/1daac840a2b05929c0a0c3b1b9968e3420aaf5ad)), closes [#32](https://github.com/DevXoje/youtube-channel-format/issues/32)
* **verify:** deleted approvals file breaks the chain; merges never introduce records ([#23](https://github.com/DevXoje/youtube-channel-format/issues/23)) ([8547424](https://github.com/DevXoje/youtube-channel-format/commit/8547424284bda0116ad1fb4cb46600e29e7bb849))
* **verify:** do not bind video.yaml to approvals ([8e37e21](https://github.com/DevXoje/youtube-channel-format/commit/8e37e217e8c6cd655738211405fdd463ba350522)), closes [#32](https://github.com/DevXoje/youtube-channel-format/issues/32)
* **verify:** keep the v4 storyboard binding after a contract downgrade ([1c7fa3b](https://github.com/DevXoje/youtube-channel-format/commit/1c7fa3bd293bf0fb1dd55641941e3416368b5496)), closes [#32](https://github.com/DevXoje/youtube-channel-format/issues/32)
* **verify:** neutralise clone signing config, split --pin, report legacy signers file ([9207555](https://github.com/DevXoje/youtube-channel-format/commit/9207555aa728b927ef3744ce26e23597e9c4b5d7))
* **verify:** reject git tree entries that fold onto bound paths ([60defd7](https://github.com/DevXoje/youtube-channel-format/commit/60defd713b90adc54ce2cbdfcb04dd35d635eda3)), closes [#32](https://github.com/DevXoje/youtube-channel-format/issues/32)
* **verify:** signed merge records arm the deletion break ([#23](https://github.com/DevXoje/youtube-channel-format/issues/23)) ([62ba852](https://github.com/DevXoje/youtube-channel-format/commit/62ba8520bf4ee5e3713642803e61c45ee57f3538))
* **verify:** topo-order history walk; any signed records arm the deletion break ([#23](https://github.com/DevXoje/youtube-channel-format/issues/23)) ([384846e](https://github.com/DevXoje/youtube-channel-format/commit/384846ed9706d48ecfb27a76943e31291ce2355f))
* **verify:** unreadable approvals history cannot launder records; check lists unreadable videos ([#23](https://github.com/DevXoje/youtube-channel-format/issues/23)) ([fa5b54a](https://github.com/DevXoje/youtube-channel-format/commit/fa5b54acfa830d94cae19230aeb5002c766e1ff6))
* **verify:** unreadable approvals.yaml cannot launder records; invalid record cannot hide a video ([f19ce62](https://github.com/DevXoje/youtube-channel-format/commit/f19ce6241c9d21c2a547ec304b87bddc78976b5c))


### Documentation

* **adr:** design for unreadable approvals history and invalid records ([#23](https://github.com/DevXoje/youtube-channel-format/issues/23)) ([0af98f9](https://github.com/DevXoje/youtube-channel-format/commit/0af98f9e411dbfb41341eba6dc053fd5c6c04581))
* **adr:** plan agent signature verification in the format library ([935268f](https://github.com/DevXoje/youtube-channel-format/commit/935268fc6a2b9cf51ffb814d3f2a102d662d1c89))
* **adr:** propose decisions for [#10](https://github.com/DevXoje/youtube-channel-format/issues/10) verification follow-ups ([e97ead8](https://github.com/DevXoje/youtube-channel-format/commit/e97ead89e42531ee8594895b6aa176135662c991))
* **adr:** propose manual media checks in signed approvals ([#20](https://github.com/DevXoje/youtube-channel-format/issues/20)) ([9d68a93](https://github.com/DevXoje/youtube-channel-format/commit/9d68a930b51ec735f7c0b19d9e7f276773c288e7))
* clarify which commits open a release PR ([f8896d5](https://github.com/DevXoje/youtube-channel-format/commit/f8896d5affd3061fe2445139c117e0dce90603b6))
* **contract:** document contract v4, Applied-Draft rule and ADR-0005 ([63ff130](https://github.com/DevXoje/youtube-channel-format/commit/63ff1302930a752af57fdacbe025af8d6b6bf80a)), closes [#32](https://github.com/DevXoje/youtube-channel-format/issues/32)
* deliverable formats, contract v3 and agent prompts ([#15](https://github.com/DevXoje/youtube-channel-format/issues/15)) ([98b741b](https://github.com/DevXoje/youtube-channel-format/commit/98b741b56614da946854cec64127539bf0bcb286))
