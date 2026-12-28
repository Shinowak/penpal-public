<div align="center">

<img src="web/icons/penpal.svg" alt="" width="72">

# PenPal

**From handwriting to a reasoned feedback sheet – on the teacher's own computer.**

PenPal reads photos of pupils' handwritten work, shows the text next to the original for checking,<br>
and prepares the marking against the teacher's own marking scheme.<br>
**The AI proposes. The teacher decides.**

[Download](https://github.com/Shinowak/penpal-public/releases) · [Install](docs/INSTALL.md) · [How it works](#how-it-works) · [Data protection](#data-protection) · **English** · [Deutsch](README.de.md)

![Status: tester version](https://img.shields.io/badge/status-tester%20version-E08A00)
![Runs on this computer only](https://img.shields.io/badge/AI-runs%20locally-1A8F4A)
![Windows · macOS · Linux](https://img.shields.io/badge/Windows%20·%20macOS%20·%20Linux-555)
![Licence EUPL-1.2](https://img.shields.io/badge/licence-EUPL--1.2-2F6FDE)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/en-texts-dark.png">
  <img src="docs/img/en-texts.png" alt="PenPal, step Texts: the handwritten page on the left, each line with the text that was read on the right" width="900">
</picture>

</div>

## Why PenPal

Marking handwritten tests takes evenings and weekends: deciphering, comparing every answer with the marking scheme,
writing a fair and well-reasoned sheet for each pupil. AI can take over much of that routine – but pupils' work is
personal data of minors, and most AI tools send it to a cloud.

| | |
|---|---|
| 🔒 **Stays on your computer** | The AI model runs locally. No cloud, no account, no telemetry. |
| ✍️ **Reads handwriting** | Every line of the photo stands next to the text that was read, ready to correct. |
| ⚖️ **Marks by your scheme** | Each expectation is checked one by one, with quotes from the pupil's text as evidence where there are any. |
| 🧑‍🏫 **You decide** | Nothing counts until you confirm it. Your own grade always wins. |

## How it works

**1 · Assignment** – Enter the tasks, points and marking scheme, read them from a file or let the AI draft them. Say what
counts, how strictly and in which tone. Without your guidance there is no AI assessment.

**2 · Pages** – Drop all photos of the class at once. PenPal reads the names and sorts the pages to the pupils.

**3 · Texts** – Check the text against the photo, line by line.

**4 · Assess** – Your first impression stands next to PenPal's checklist. Change, discuss or confirm the proposal.

**5 · Output** – Feedback sheets as Word files (as PDF too, if LibreOffice is installed), a class overview and an Excel table.

<img src="docs/img/en-assess.png" alt="Step Assess: grade proposal, the teacher's impression next to PenPal's checklist, and the feedback sheet with the reasons" width="900">

<details>
<summary><b>More pictures</b>: assignment, pages, output</summary>
<br>
<img src="docs/img/en-setup.png" alt="Step Assignment: tasks with points, marking scheme and the teacher's guidance" width="900">
<img src="docs/img/en-subs.png" alt="Step Pages: every pupil with photos, state of the text, assessment and grade" width="900">
<img src="docs/img/en-export.png" alt="Step Output: average, grade distribution and the expectations most often missed" width="900">
</details>

The pictures show an invented class, no real pupils.

## What PenPal can do

- **European Schools first:** the subjects of the European Schools with their official assessment criteria, read from the
  official syllabus, and their grading scales (A–FX, 0–10).
- **Other schools too:** German scales (1–6, 0–15 points, decimal), percent, or your own scale.
- **Same standard for everyone:** *Check consistency* compares the judgements across the class.
- **An assistant that knows the work:** one conversation for each assignment and one for each submission. It answers questions
  and proposes changes as cards. You apply them or not.
- **Learns from you, visibly:** if you often change its proposals in the same way, PenPal suggests a rule that you can read,
  change and delete. The optional fast reader learns the handwriting of your pupils from checked texts.
- **Choose and swap the AI:** the setup suggests an AI engine and a model for your computer, with reason, download size and
  expected time. You can change both later.
- English and German, light and dark, with an explanation next to the controls.

## What it cannot do yet

- **Judge language in handwriting.** While reading, the AI silently corrects many spelling mistakes (24 of 33 in a
  small measurement of our own). In handwritten work the teacher therefore judges the language from the photo. Typed work is not affected.
- **Read without mistakes.** That is why checking the texts is a step of its own.
- **Run well on every computer.** Without a graphics card, reading one page can take several minutes. With 8 GB of
  memory only a small model fits: it reads less accurately, and the points it suggests are only a rough starting point.

This is a **tester version**. PenPal is developed and used on Linux with an AMD graphics card. The packages for Windows and
macOS are installed and tried automatically when they are built. On real Windows and Mac computers and with NVIDIA graphics
cards PenPal has **not been tested yet**.

## Install

Download the package for your system from the [releases](https://github.com/Shinowak/penpal-public/releases) and follow
[`docs/INSTALL.md`](docs/INSTALL.md) (German). On the first start PenPal sets up the AI and explains every step.

| Your computer | AI engine the setup suggests |
|---|---|
| Graphics card with 16 GB or more, Mac with 24 GB or more | [Magnitude](https://magnitude.dev) |
| Graphics card with 8 to 12 GB, Mac with 16 GB, laptop with 16 GB (slow) | [Ollama](https://ollama.com) |
| 8 GB of memory without a graphics card, Mac with 8 GB, graphics card with 6 GB | [Ollama](https://ollama.com) with a small model (with limits, see above) |

[Strata](https://github.com/Niko1221/Strata) can be chosen as an experimental third engine. Macs need an Apple chip (M1 or newer).

<details>
<summary><b>Run from source</b> (Linux, macOS)</summary>

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -r requirements.txt
./run.sh
```

On Linux PenPal uses GTK and WebKit from the distribution (`python-gobject`, `webkit2gtk-4.1`).
</details>

## Data protection

- **Pupils' work never leaves the computer.** PenPal uses the internet only for programs, models and updates, and to
  fetch official curricula.
- **Names are hidden before assessing.** Names in the text are masked and names on photos are covered.
  When in doubt PenPal hides too much rather than too little.
- **You can see and delete everything.** The data lies in ordinary folders in `Documents/PenPal`, and PenPal can
  remind you of a deletion date for each class.
- **AI content is labelled**, in the window and on the feedback sheet.

> [!IMPORTANT]
> PenPal is not legal advice. Under the EU AI Act, AI that evaluates learning outcomes is in principle high-risk. PenPal is
> built as a preparatory tool, but whether the exception for such tools applies has not been legally settled. Before using
> it with real pupils' work, involve your school management and data protection officer. Details:
> [`docs/KONZEPT.md`](docs/KONZEPT.md#recht-keine-rechtsberatung) (German).

## Take part

Found a mistake or missing something? Open an [issue](https://github.com/Shinowak/penpal-public/issues), please **without pupils'
names, photos or texts**. For larger changes, talk to us in an issue first. Contributions are made under the same licence.

Good to read: [concept](docs/KONZEPT.md) · [interface rules](docs/DESIGN.md) · [decisions](docs/adr/) ·
[terms](GLOSSARY.md) · [measurements of the models](docs/model-tests.md) (mostly German)

## Licence

Copyright © 2026 Maik Nowak. Licensed under the [EUPL-1.2](LICENSE), the open-source licence of the European Union.

You may use, change and share PenPal free of charge. If you pass it on, changed or not, or offer it to others over a network,
you must keep the copyright notices, mark your changes, and make the source code available under the same licence (or one the
EUPL names as compatible). The licence gives no right to the name PenPal. The text of the licence decides, not this summary.
Parts by others keep their own licences, see [`requirements.txt`](requirements.txt) and *About PenPal* in the program.

Built by Maik Nowak together with Claude (Anthropic).
