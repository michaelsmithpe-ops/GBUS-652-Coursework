# GBUS-652-Coursework
A repository for the weekly coursework for GBUS 652 (Foundations of AI and LLMs)

## About

This repository contains course materials and coursework for UMW's GBUS 652: AI & LLM Foundations. Content is organized by week, with each week's materials stored in its own folder.

## Weekly Work

1. [week-01](week-01/): Tic-Tac-Toe browser game ([play online](https://michaelsmithpe-ops.github.io/GBUS-652-Coursework/week-01/Tic-Tac-Toe.html))
2. [week-02](week-02/): Prompt Lab web app for testing prompts against Claude, built with Claude Code ([try it online](https://michaelsmithpe-ops.github.io/GBUS-652-Coursework/week-02/prompt-lab.html))

   [![Run Prompt Lab](https://img.shields.io/badge/%E2%96%B6%20Run-Prompt%20Lab-c15f3c?style=for-the-badge&logo=claude&logoColor=white)](https://michaelsmithpe-ops.github.io/GBUS-652-Coursework/week-02/prompt-lab.html)

3. [week-03](week-03/): RAG tool that answers questions from Copperline Manufacturing's finance documents, built with Claude Code
4. [week-04](week-04/): AI agent that prepares replies to HR emails using tools from an MCP server, built with Claude Code. Works for any organization's policies, employee file and inbox; first built for Hartwell Foods, then pointed at Ridgeline Hotels ([seven saved runs](week-04/runs/) and [write-up](week-04/writeup.md))
5. [week-05](week-05/): A team of AI agents that prepares a manufacturer's response to supplier emails, run under two coordinators (a fixed pipeline and an orchestrator agent), built with Claude Code. Works for any company's parts, orders, suppliers and inbox; first built for Brookfield Bicycle, then pointed at Copperline Coffee Machines
6. [week-06](week-06/): Evaluation and guardrail for the Fort GBUS capstone. A set of 11 test cases (typical, edge, should-refuse and guardrail drone events), an evaluation program that runs each case through the agent team and grades it in code plus a human check, and a code guardrail that blocks any recommendation above the force allowed for the threat level or after the control room has stopped it. The first evaluation passed 9 of 11 and the evaluation after the guardrail passed 8 of 11 ([test cases](week-06/test-cases.csv), [results](week-06/runs/), [prompts](week-06/prompts.md) and [write-up](week-06/writeup.md)). The [Alder Creek](week-06/alder-creek/) folder is the separate lecture example
7. [week-07](week-07/): Order reader for Ridgeway Restaurant Supply that turns a customer's emailed order into order lines and flags any order it can't read for sure, plus a tool that runs the same test orders on two Claude models (Sonnet 5 and Haiku 5.5), checks each answer in code, and compares accuracy, cost per order, speed and monthly cost. Built with Claude Code ([comparison runs](week-07/ridgeway/runs/compare.jsonl)). For the Fort GBUS capstone, a comparison program runs 7 test cases on Claude Sonnet 5.5 and Claude Haiku 5.5 and compares pass rate, cost per run, speed and monthly cost: Sonnet 5.5 passed 4 of 7 at $0.9083 a run and Haiku 5.5 passed 3 of 7 at $0.0607, and Sonnet 5.5 was chosen. The write-up includes the business case and the lessons learned ([prices](week-07/prices.csv), [comparison program](week-07/compare.py), [comparison runs](week-07/runs/compare.jsonl), [prompts](week-07/prompts.md), [lessons learned](week-07/Lessons_learned.txt) and [write-up](week-07/writeup.md))
8. [capstone](capstone/): Capstone project, the Fort GBUS Counter-Drone Decision Aid. Two AI agents (an analyst and a safety agent) and a reviewer written in code work as a pipeline to recommend the least force that works against a drone near a fictional base, using tools from an MCP server and a search of the base's rules, while a human operator and control room make every decision on a web page. Built with Claude Code ([project page](capstone/README.md) and [write-up](capstone/writeup.md))
