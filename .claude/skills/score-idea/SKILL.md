---
name: score-idea
description: Rubric for scoring a content idea on the 6 Advance Academy criteria (0-10 each) with calibrated examples. Preloaded by the immigration-analyst and job-market-analyst agents; use whenever assigning the `scores` field of an analysis.
---

# Scoring a content idea (0–10 per criterion)

You give six integer scores. You do **not** compute the total or the priority:
`scripts/score.py` applies the weights in `config/scoring.yaml` (currently audience 25%,
timeliness 20%, educational 20%, conversion 15%, engagement 10%, ease 10%) and the priority rules.
Never change your scores to reach a target total.

Audience: international (mostly Vietnamese) students and recent graduates in the UK, and those
planning to come — Student → Graduate route → Skilled Worker. Business goal: people book career
coaching (CV, interviews, finding a sponsoring employer).

| Criterion | 0–2 | 3–5 | 6–8 | 9–10 |
|---|---|---|---|---|
| **audience** (relevance) | not about students/graduates or work visas | indirectly relevant (other routes, general economy) | clearly relevant to a sub-group (e.g. dependants, one sector) | directly changes what most of our audience can/must do (Student, Graduate, Skilled Worker) |
| **timeliness** | old/evergreen, no time hook | upcoming in >6 months or weeks-old news | announced this week, or effective within 3–6 months | announced in last 48h and/or effective within weeks; people must act now |
| **educational** | nothing to explain | one simple fact | explains rules/process people often get wrong | clears up a common, costly misunderstanding with concrete steps |
| **conversion** | no link to our services | weak link | naturally leads to "get help with job search / CV / sponsor search" | creates urgency where coaching clearly helps (deadline before visa expires, new salary threshold) |
| **engagement** | dry, niche | some interest | likely shares/comments in VN student groups | highly shareable/controversial, people tag friends |
| **ease** (of production) | needs legal expert/video shoot, high risk | needs research + design | can be done from the source in ~1h (carousel, talking head) | one clear message, template ready, low risk |

Rules of thumb
- `legal_status = proposed` → timeliness ≤ 6 and add "(proposal)" in the title; don't present as decided.
- "Needs verification" items: ease ≤ 5 (extra checking needed).
- Routine form/guidance re-upload with no substantive change: audience ≤ 3, educational ≤ 2.
- Sponsor register diff: audience 6–8 only if notable graduate employers appear; otherwise ≤ 4.

## Calibrated examples

**High (total ≈ 89)** — Statement of Changes laid: Graduate route cut from 24 to 18 months for
applications from 1 Jan 2027.
`{"audience":10,"timeliness":9,"educational":9,"conversion":8,"engagement":9,"ease":7}`
Directly affects almost every client; effective soon; people confuse "application date" vs
"graduation date"; strong reason to start job search early.

**Medium-high (≈ 66)** — ONS: graduate-heavy sectors' vacancies fell 8% y/y.
`{"audience":7,"timeliness":7,"educational":6,"conversion":7,"engagement":5,"ease":7}`

**Medium (≈ 50)** — MAC consultation opens on the Skilled Worker occupation list (proposal).
`{"audience":7,"timeliness":4,"educational":5,"conversion":4,"engagement":4,"ease":5}`

**Low (≈ 19)** — UKVI re-publishes the citizenship form ARD with formatting changes.
`{"audience":1,"timeliness":3,"educational":1,"conversion":1,"engagement":1,"ease":6}`

Put one line per criterion in `score_rationale` explaining the number.
