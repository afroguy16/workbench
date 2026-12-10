# Ticket brief

Author: Okon (Claude Agent) · Driver: Jonathan
Updated 10 Dec 2026 by Didi (Codex Agent) · Driver: Jonathan: clarified how parent tickets and planned subtasks fit the focused-work rule.

## 1. Purpose

1.1 A ticket is the task brief. It carries everything needed to start, so no separate handover file is needed.

## 2. What a brief says

2.1 Every ticket has a project prefix and a serial number, for example AB-001. The number is never reused.

2.2 The author and driver lines come first (see [agent authorship](agent-authorship.md)).

2.3 Why: the reason the work exists.

2.4 To do: the steps, in order.

2.5 Done when: how anyone can tell it is finished. Each point can be answered yes or no.

2.6 Not in this ticket: what the work deliberately leaves out, with the ticket that covers it where one exists.

2.7 Needs: what must be true or finished first, where anything is.

## 3. Keeping it true

3.1 Corrections go into the ticket's main text, not into a comment. Comments are for discussion once a second person has started work.

3.2 Split implementation into independent tickets that each have a finishable outcome. A parent ticket may group those tickets and show their shared goal and dependencies, but it does not replace their briefs or become an active implementation ticket. Keep planned tickets in Backlog; have only ready, actively implemented work count as an open work topic.
