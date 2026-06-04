# WoW Quest Optimization

Project for the Methods of Optimization course.

The goal is to formulate and solve the problem of efficient character leveling in World of Warcraft as a discrete optimization problem.

## Main idea

We model quests and repeatable activities as optimization items with:

- XP reward
- estimated completion time
- level requirements
- source / route information

The basic problem is:

minimize total time

subject to reaching target XP.

## Methods

- Greedy baseline by XP per minute
- 0-1 dynamic programming
- Scenario analysis for:
  - 1–80 all quests
  - 1–80 Dragonflight
  - 80–90 Midnight
  - 80–90 with repeatable activities
  - route-based scenarios

## Data sources

- Wowhead
- APR / Azeroth Pilot Reloaded
- Follow The Arrow
- Noob Club
- Icy Veins

## Project structure

```text
data/                         generated datasets and results
*.py                          parsers, dataset builders, optimization scripts
*.sh                          pipeline scripts
README.md                     project description
