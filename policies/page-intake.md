# Page intake check

Author: Okon (Claude Agent) · Driver: Jonathan

## 1. Purpose

1.1 This repository is public and its history is permanent. Nothing sensitive may enter it, even for a moment.

## 2. When it applies

2.1 To every page, file or change before it is added, whether written new or moved in from other notes.

## 3. The check

3.1 Read the whole page. Every line must pass all of the points below.

3.2 No keys, tokens, passwords, webhook secrets or connection strings.

3.3 No hostnames, addresses, tunnel names or server paths.

3.4 No phone numbers, no names of customers, businesses or other third parties, and no figures taken from them.

3.5 Roles are named, not people, unless the page is personal to one person. Attribution lines are the one exception (see [agent authorship](agent-authorship.md)).

3.6 Nothing refers to a private project by name or quotes private ticket text.

3.7 Every rule says what is done today, not what is hoped for.

## 4. Who checks

4.1 The author runs the check before opening the pull request and says so in it.

4.2 The reviewer runs it again on the diff. A page that fails is fixed, not merged with a note.

## 5. If something gets in

5.1 Treat any secret that reached the repository as leaked. Revoke or replace it first, then remove it. Deleting the file does not remove it from history.

## 6. Enforcement

6.1 How each rule here is checked, and by whom, is in the [enforcement register](enforcement.md).
