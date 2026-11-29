# r2 comparison, judge = Claude Sonnet 5 (ReviewBench default), run 2026-11-28 00:04-05:43 PT

Arms: Claude = claude-fable-5-2 (pinned), Codex = gpt-6-astra effort high (CLI 0.172.0). 25 PRs: emdash (23.5k diff lines) completed under Codex on 11-28 15:01 after the ChatGPT Pro upgrade and judged by Sonnet 5 per arm, merged with scripts/eval/merge-pr.ts; the 24-PR files are kept in scoring/pre-emdash-24pr/.

Columns: G-recall / G-prec = ReviewBench grounded recall and precision (grounded precision = matched_tp / matched);
A-prec = augmented precision ((matched_tp + novel_tp) / findings). Correction 2026-11-28 13:05: the first version of this
file (06:10) showed only the augmented precision under the heading "precision", and the 06:10 chat report called it
grounded precision; the Codex audit of 12:30 caught it. Recall numbers were correct.

```
25 PRs scored by every arm

arm                      findings matchedTP novelTP  FP   covered G-recall  G-prec  A-prec
codex                         105        54      44   7    64/342    18.7%   94.7%   93.3%
codex+claude-add              253       123     109  21   143/342    41.8%   88.5%   91.7%
codex+claude-filter           253       125     106  22   146/342    42.7%   88.0%   91.3%
claude                        312       150     121  41   193/342    56.4%   80.2%   86.9%
claude+codex-add              357       157     156  44   198/342    57.9%   81.3%   87.7%
claude+codex-filter           322       143     147  32   179/342    52.3%   83.1%   90.1%

per PR: covered/golden (fp)  for codex | codex+claude-add | codex+claude-filter | claude | claude+codex-add | claude+codex-filter
AA-Factory_aafactory-prototype_17-a1978cb7          3/9 (0) |    7/9 (0) |    7/9 (0) |    7/9 (0) |    7/9 (0) |    7/9 (0)
AY2526S2-CS2103T-W14-3_tp_152-e0a9ce03             0/14 (0) |   3/14 (0) |   3/14 (0) |   4/14 (1) |   5/14 (1) |   5/14 (0)
DisciplinedSoftware_Codebase-Conversion_1-4b46d6  11/29 (3) |  16/29 (2) |  17/29 (3) |  19/29 (2) |  19/29 (2) |  19/29 (2)
Marvell-Consulting_statswales-frontend_626-30ba2    0/6 (0) |    4/6 (1) |    4/6 (1) |    3/6 (1) |    3/6 (1) |    3/6 (1)
NCATSTranslator_translator-ingests_336-efb31e9c    5/17 (0) |   7/17 (1) |   8/17 (1) |   9/17 (1) |  10/17 (2) |   8/17 (1)
PaulStSmith_figlet-comment-generator_32-1d0b6642    1/9 (0) |    5/9 (2) |    6/9 (2) |    4/9 (7) |    4/9 (8) |    3/9 (3)
PierreJanineh_TechDebtMCP_135-16a54f0f              0/9 (0) |    0/9 (1) |    0/9 (1) |    7/9 (4) |    7/9 (5) |    3/9 (3)
allan-mobley-jr_gimmes_468-e1477f8b                 1/6 (0) |    4/6 (0) |    4/6 (0) |    6/6 (0) |    6/6 (0) |    5/6 (1)
ardevd_jadx-collaboration_3-853179dc                2/8 (0) |    4/8 (0) |    4/8 (0) |    5/8 (0) |    5/8 (0) |    4/8 (0)
brexhq_CrabTrap_15-5ef0884c                        1/15 (0) |   5/15 (0) |   5/15 (0) |   9/15 (2) |   9/15 (1) |   9/15 (2)
brianc_node-postgres_3650-b922f0dd                 3/11 (0) |   6/11 (0) |   6/11 (0) |   4/11 (1) |   6/11 (1) |   6/11 (0)
cmik_apilix_12-0c34439a                            7/32 (1) |  12/32 (1) |  12/32 (1) |  19/32 (2) |  19/32 (2) |  19/32 (1)
gagneurlab_PROTRIDER_10-b462b109                   4/21 (0) |  14/21 (2) |  14/21 (2) |  15/21 (3) |  16/21 (3) |  16/21 (3)
k1LoW_gh-copilot-review_9-f9828193                  4/7 (0) |    5/7 (0) |    6/7 (1) |    5/7 (0) |    5/7 (1) |    4/7 (0)
konturio_disaster-ninja-fe_1230-d169e9da           4/13 (0) |   6/13 (1) |   5/13 (1) |  10/13 (0) |  11/13 (0) |  11/13 (0)
mheuss_chronicle_14-04ac4c02                       0/10 (0) |   3/10 (1) |   3/10 (1) |   5/10 (4) |   5/10 (4) |   5/10 (4)
renedierking_LANdalf_88-bc1698f4                    1/6 (0) |    4/6 (0) |    5/6 (0) |    4/6 (1) |    4/6 (1) |    3/6 (0)
scotthamilton77_agents-config_1-1fc78970           1/24 (1) |   2/24 (3) |   2/24 (3) |   3/24 (2) |   4/24 (1) |   4/24 (0)
scottlz0310_Mcp-Docker_29-e7705d26                 4/22 (0) |   9/22 (0) |   9/22 (0) |   9/22 (2) |   9/22 (1) |   8/22 (1)
sdsykes_fastimage_165-8fc7cd32                     3/14 (0) |   9/14 (2) |   8/14 (1) |   9/14 (2) |   9/14 (3) |   8/14 (3)
simnaut_emdash_2-41d75006                           1/6 (1) |    1/6 (1) |    1/6 (1) |    2/6 (1) |    2/6 (1) |    1/6 (1)
superhighfives_pika_200-b227aff0                   3/18 (0) |   6/18 (0) |   6/18 (0) |  10/18 (0) |  11/18 (0) |   8/18 (0)
superyyrrzz_ForgeMap_106-2f3977ed                  2/15 (0) |   4/15 (2) |   4/15 (2) |  11/15 (2) |  10/15 (3) |   8/15 (3)
vanyastaff_nebula_224-d5ba86dd                      1/9 (1) |    4/9 (0) |    4/9 (0) |    7/9 (2) |    6/9 (2) |    6/9 (1)
wirechat_wirechat_183-6e3156e7                     2/12 (0) |   3/12 (1) |   3/12 (1) |   7/12 (1) |   6/12 (1) |   6/12 (2)
```
