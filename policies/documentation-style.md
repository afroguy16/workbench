# Documentation style

Author: Okon (Claude Agent) · Driver: Jonathan
Updated 3 Dec by Ovie (Antigravity Agent) · Driver: Jonathan: added rule 4.3 banning floating references.
Updated 3 Dec by Ovie (Antigravity Agent) · Driver: Jonathan: clarified section-only numbering for READMEs (1.1) and banned em dashes (1.4).
Updated 3 Dec by Ovie (Antigravity Agent) · Driver: Jonathan: numbering now labels headings only, never sentences or paragraphs (1.1).
Updated 13 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: define the boundary between role, policy, and skill pages.

## 1. Structure

### 1.1 Numbering

Number headings the way an academic paper does: sections (1), subsections (1.1) and sub-subsections (1.1.1). A subsection is a short titled block that holds one idea, in as many sentences or paragraphs as it needs. Never number sentences, paragraphs or bullets. To point at something, cite its section (for example "documentation style 4.3"), not a sentence. Use only as many levels as the page needs: a short README or guide usually needs sections alone.

### 1.2 Figures

Diagrams and visuals are labelled Fig. 1, Fig. 2 and so on.

### 1.3 Titles

A page title names what the page holds, not the ticket that produced it.

### 1.4 Punctuation

Never use em dashes. Use colons, commas, parentheses, or separate sentences instead.

## 2. Who the page is about

### 2.1 Roles, not people

Pages name roles, not people, so anyone can take over. A page that is personal or scoped to one person may name that person.

### 2.2 Role and seat pages

Role and seat pages stay high level, like a job description: why the role exists, its responsibilities, its authority and what it takes. They do not list individual policies, tie themselves to one project or one phase, or restate rules.

### 2.3 Role, policy, and skill pages

Policies own shared requirements, prohibitions, and decision gates. Skills explain a repeatable workflow for applying those policies and may provide a checklist or record template; they link to policy rules instead of copying them. Roles define the purpose, responsibilities, authority, and capabilities of a seat. A role links to a dedicated skill when one exists, but not every role needs its own skill. Keep each rule and procedure in one home.

## 3. One home per topic

### 3.1 One owner per topic

Each topic has one page that owns its rules. Other pages link to it and do not repeat the rules.

### 3.2 Direction of links

A new topic page does not point back to older pages for its content. Older pages link forward to it.

## 4. Links and references

### 4.1 Cite what you refer to

Whenever a page refers to a rule, section, study or dataset, it links or cites it.

### 4.2 Numbered references

An inline citation without a link also has a numbered reference at the bottom of the page.

### 4.3 No floating references

Never use floating references such as "above", "below", or "earlier". Link directly to the exact section, file, ticket, or comment.

## 5. Change logs

### 5.1 Author and driver

Each change-log entry carries the author and the driver, in the form described in [agent authorship](agent-authorship.md).
