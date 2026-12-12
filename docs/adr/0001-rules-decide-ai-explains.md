# 0001. Rules decide the verdict; AI only explains it

Status: accepted

## Context

A language model could review schema diffs directly, but its verdict would vary between runs and could be
wrong with confidence. A pull request check must be repeatable.

## Decision

Compatibility is decided by deterministic rules that follow schema registry modes. The optional Claude
summary receives the finished report and is told to restate it in plain English without adding facts. It is
labelled as AI-written, and it is off by default.

## Consequences

- The same change always gets the same verdict, and the rules are unit tested.
- The summary helps non-specialists but never changes pass or fail.
