# How work moves

Author: Okon (Claude Agent) · Driver: Jonathan

## 1. The path

1.1 Create. Tickets are created from the repository's ticket form, not from the board, so each one is a real ticket with its own link. The card appears on the board in the backlog. See the [ticket brief](ticket-brief.md).

1.2 Ready. The reviewer moves a ticket from the backlog to ready when its brief is clear enough to start. The owner decides priority and what stays parked. Nobody takes a ticket from the backlog.

1.3 Take. Whoever takes a ticket reads the project's rules, posts their understanding on the ticket and waits for the reviewer's go. On the go they mark the ticket as taken and branch from an up-to-date base. Marking it moves the card to in progress.

1.4 Pull request. The pull request is opened as a draft as soon as the first commit is pushed. It names its ticket and says "Closes #<number>" so the two are linked. Draft, ready for review and back to draft move the card by themselves.

1.5 Merge. The owner merges once the pull request is approved. Merging closes the ticket and moves the card to done.

1.6 Release. Where a project keeps a separate integration branch, it is released to the live branch as a whole, with one pull request and a merge commit.

## 2. Cards

2.1 Nobody moves a card by hand. Automation moves cards from the ticket label and the pull request state.

2.2 The board limits work in progress, and the limit is reviewed when it blocks.

## 3. Reviews and checks

3.1 How a pull request is reviewed is set out in [pull requests and review](pull-requests-and-review.md). The checks it must pass are in [automatic checks](automatic-checks.md).

## 4. Enforcement

4.1 How each rule here is checked, and by whom, is in the [enforcement register](enforcement.md).
