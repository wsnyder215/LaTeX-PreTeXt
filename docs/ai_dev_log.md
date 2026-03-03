# AI Dev Log

<!--
TEMPLATE - Copy this section for each new entry:

## Entry N - [Brief title]

**Date:** YYYY-MM-DD

**Goal:** [What you were trying to accomplish]

**Tool used:** [e.g., ChatGPT, Claude, Copilot, none]

**Prompt/Question:** [What you asked the AI, or describe the problem]

**AI Response:** [Key suggestions or guidance received]

**Changes Made:** [Actual code/files modified]

**Testing:** [How you verified it works]

**Result:** [Did it work? Any issues?]

---
-->

## Instructions

Keep entries lightweight with bullet points or brief paragraphs. Copy the template above (in the HTML comment) for each new entry. Be specific about what you changed and tested.

---

## Entry 7 - Paper Analyzer Workflow Extensions

**Date:** 03/03/2026

**Goal:** Utilize a more complex graph workflow in an information extraction 'app' for research texts.

**Tool used:** claude

**Prompt/Question:** "find some elsevier research articles blocked by a paywall. Make them recent... Not like that! I don't want you to give me access to them, just to find articles that have a paywall. I'm testing a model workflow to see how it works with summarizing articles it can't fully access... "

**AI Response:** gave some article links, none of which proved to be quite what I was looking for. 

**Changes Made:** graph.py, nodes.py, state.py, tools.py(?), activity1_implementation.md, activity2_exploration.md, ai_dev_log.md. 

**Testing:** Ran program with a number of research article links, as well as the built in tests. 

**Result:** Summaries generated for those for which summaries were possible. Others did not provide any information. All built in tests passed.
