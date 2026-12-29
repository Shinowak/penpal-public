<div align="center">

<img src="web/icons/penpal.svg" alt="" width="72">

# PenPal

**Less time deciphering and ticking off. More time for the judgement only you can make.**

PenPal reads photos of pupils' handwritten work and prepares the marking against your own marking scheme.<br>
Everything runs on your own computer. **The AI proposes. You decide.**

[**Download**](https://github.com/Shinowak/penpal-public/releases) · [Install](#install) · [What the AI does](#what-the-ai-does-and-what-you-do) · [Numbers](#what-we-measured) · [Data protection](#data-protection) · **English** · [Deutsch](README.de.md)

![Status: tester version](https://img.shields.io/badge/status-tester%20version-E08A00)
![Runs on this computer only](https://img.shields.io/badge/AI-runs%20locally-1A8F4A)
![Windows · macOS · Linux](https://img.shields.io/badge/Windows%20·%20macOS%20·%20Linux-555)
![Licence EUPL-1.2](https://img.shields.io/badge/licence-EUPL--1.2-2F6FDE)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/en-texts-dark.webp">
  <img src="docs/img/en-texts.webp" alt="PenPal, step Check texts: the handwritten page on the left, each line with the text that was read on the right" width="900">
</picture>

</div>

## Does this sound familiar?

The pile is on your desk. At the eighteenth paper you wonder whether you were just as strict with the third. The later it gets, the
shorter the feedback becomes.

You are not alone: **40% of teachers across OECD education systems say that too much marking is a source of stress**
([OECD, TALIS 2024](https://www.oecd.org/en/publications/results-from-talis-2024_90df6235-en/full-report/the-demands-of-teaching_0e941e2f.html)).

AI can take over much of the routine. But pupils' work is personal data of minors. It does not belong in just any chat on the
internet. If you want to use AI for marking, you need a tool that keeps the work on your own computer. That is what PenPal is for.

| | |
|---|---|
| 🔒 **Stays with you** | The AI runs on your computer. No cloud, no account, no usage statistics. |
| ✍️ **Deciphers** | Every line of the photo stands next to the text that was read. You correct reading mistakes right there. |
| ⚖️ **Gives reasons** | A judgement for each expectation, with a quote from the pupil's text where there is one. |
| 🎯 **Stays consistent** | Similar answers with different judgements are shown to you, also between paper 3 and paper 18. |
| 🧑‍🏫 **Leaves the grade to you** | Nothing counts until you confirm it. Your own grade always wins. |

## What the AI does and what you do

Think of the AI as an assistant who does the groundwork. It lays everything out for you, with evidence. The judgement stays yours.

| Step | What the AI prepares | What you decide |
|---|---|---|
| **1 · Assignment & criteria** | Reads tasks and points from the task sheet. Drafts a marking scheme if you want one. | What counts, how strictly, in which tone. **Without your guidance there is no AI assessment.** |
| **2 · Submissions** | Reads the names on the sheets and sorts the photos of the whole class. | Whether the pages are with the right pupils. |
| **3 · Check texts** | Copies out the handwriting line by line. | Whether the text is right. Photo and text stand side by side. |
| **4 · Assess** | Checks each expectation on its own, finds the matching passage, proposes points and drafts the feedback. | Every tick, every point, every sentence and the grade. |
| **5 · Output & print** | – | What is created: feedback sheets, class overview, Excel table. |

### How proposed points come about

The AI does not give a grade by gut feeling. It goes through your marking scheme and ticks off: met, partly met or not met. Next to
it you see which passage it relies on and what it finds missing. One click changes the judgement.

<img src="docs/img/en-checks.webp" alt="Assess: below the handwriting, each expectation with its tick, a quote from the pupil's text and a short reason; the points can be changed" width="900">

### An assistant that knows the work

“Why only partly for the source?” Just ask. The assistant knows the submission, your marking scheme and your guidance. It offers
changes as a card. They take effect only when you click **Apply**.

<img src="docs/img/en-assistant.webp" alt="The assistant answers a question about a submission and offers a change of points as a card with Apply and Discard" width="900">

### The same standard for everyone

*Check consistency* puts the judgements of the whole class side by side. You see where similar answers were judged differently, and
what each decision means for the points **before** you make it.

<img src="docs/img/en-consistency.webp" alt="Check consistency: two similar answers with different judgements side by side, below them the possible decisions with their effect on the points" width="900">

Your first impression counts too: you note it **before** you see the proposal, so the AI does not shape your judgement in advance.

## What we measured

| | |
|---|---|
| **97%** | of 300 important pieces of content (figures, terms, statements) on 25 handwritten pages were read correctly |
| **84%** | of 180 single judgements were the same as in a reference marked by hand, **98%** at most one step apart |
| **67%** | of 79 assessed tasks were at most one point away from the confirmed points, 35% exactly the same |

The third row is the reason why you confirm every proposal: it is a good starting point, not a finished result.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/en-time-dark.svg">
  <img src="docs/img/en-time.svg" alt="Computing time of the AI for 25 pupils with 2 pages and 2 tasks each: graphics card with Magnitude 39 minutes, graphics card with Ollama and a large model 4 hours 38 minutes, computer with 8 GB and no graphics card 3 hours 50 minutes" width="900">
</picture>

This is time the computer works, not you. You can start the class in the afternoon and check finished proposals while the others are
still being written.

**And your time?** We have not measured it yet, so there is no number here. What goes away is mostly deciphering, sorting, adding up and
the first draft of the wording. What stays is checking and deciding. The best way to find out is to compare for yourself: mark some
papers as usual and some with PenPal. We would love to hear your times as [feedback](#take-part).

<details>
<summary><b>How this was measured</b>, and what the numbers do not say</summary>
<br>

- **Reading:** 25 pages from three subjects, model Qwen 3.8 27B. **Judgements:** a Year 7 biology test, 10 pupils, the same model.
  **Points:** the same test, 79 assessed tasks. The confirmed points started as proposals of this model, which favours the result.
- **Times:** a computer with an AMD Radeon RX 6800 (16 GB) on Linux, one run with 8 assessments for each setup. Magnitude: Qwen 4 35B in
  its compact version, 18 s per page and 29 s per task. Ollama: Qwen 3.8 27B, 39 s and 295 s.
- **8 GB:** simulated on a throttled desktop computer, Qwen 3.5 2B, 210 s per page and 55 to 77 s per task. A real laptop is probably
  slower. The small model also reads less accurately.
- **Not included** are loading, sorting and writing the overall feedback.
- The samples are small. All measurements, including the unfavourable ones: [`docs/model-tests.md`](docs/model-tests.md) (German).
</details>

## The result: a feedback sheet with reasons

Every pupil gets points they can follow, a reason for each task, strengths and the next steps. You adapt the sheet and create it as a Word
file, as a PDF too if LibreOffice is installed.

<img src="docs/img/en-sheet.webp" alt="Feedback sheet: the teacher's own impression next to the checklist, below it the result, the grade and the reason for each task" width="900">

<details>
<summary><b>More pictures</b>: assignment, submissions, grade distribution</summary>
<br>
<img src="docs/img/en-setup.webp" alt="Step Assignment: tasks with points, marking scheme and the teacher's guidance" width="900">
<img src="docs/img/en-subs.webp" alt="Step Submissions: every pupil with photos, state of the text, assessment and grade" width="900">
<img src="docs/img/en-export.webp" alt="Step Output: average, grade distribution and the expectations most often missed" width="900">
</details>

*All pictures show an invented class. The pupils' texts, assessments and answers in them are examples written by hand.*

## Easy to start

**The tutorial takes you through your first assignment.** In eleven steps it highlights exactly the place where you go on. You work as
usual and can end it at any time. Next to the controls, a **?** explains what they do.

<img src="docs/img/en-tutorial.webp" alt="The tutorial highlights the area for checking texts; a bubble next to it explains step 8 of 11" width="900">

> [!TIP]
> **Try it without any risk:** write two or three short answers by hand yourself, take photos and have them assessed. This shows you
> whether PenPal suits you, without a single real pupil's paper.

## Set it up the way you work

| You choose | Options |
|---|---|
| **Standard** | Your own guidance, strictness (generous, normal, strict), tone of the feedback (encouraging, neutral, direct) |
| **Grading scale** | European Schools (A–FX, 0–10), German grades 1–6, 0–15 points, decimal grades, percent or your own scale |
| **Thoroughness** | How long the AI thinks, for all tasks or only for the difficult ones |
| **Second opinion** | A second AI model assesses independently and shows where it judges differently (off at first) |
| **Pace** | Step by step, or *Quick marking*: reading, sorting and assessing in one go |
| **Feedback sheet** | Which parts it contains |
| **AI engine and model** | The setup suggests what suits your computer, with reason, download size and expected time. You can change both later. |
| **Interface** | English or German, light or dark, text size, with or without guiding texts |

<img src="docs/img/en-engines.webp" alt="Setup: three AI engines to choose from, each with model, download size, expected time, advantage and drawback; one is recommended for this computer" width="900">

<details>
<summary><b>More about the settings</b>: models and appearance</summary>
<br>
<img src="docs/img/en-models.webp" alt="Change the AI model: one model for everything or several, with the second opinion and the model for the assistant" width="900">
<img src="docs/img/en-settings.webp" alt="Settings: AI model, appearance, size, colours and how PenPal reads" width="900">
</details>

**For European Schools** PenPal reads the official assessment criteria from the official syllabus. **PenPal learns visibly:** if you often
change proposals in the same way, it suggests a rule. You can read, change and delete it.

## Data protection

- **Pupils' work does not leave the computer.** PenPal uses the internet only for programs, models and updates, and to fetch official
  curricula.
- **The AI gets no names for assessing either.** Names in the text are replaced and names on photos are covered. When in doubt PenPal
  hides too much rather than too little.
- **Private mode:** with a PIN, the screen shows only codes such as “S-06”, handy in the staff room or on a projector.
- **Encryption** of the stored data can be switched on. Files you create (Word, PDF, Excel) stay readable.
- **Visible and deletable:** everything lies in ordinary folders in `Documents/PenPal`. For each class you can set a deletion date that
  PenPal reminds you of.
- **Open:** anyone can read the source code. AI content is labelled in the window and on the feedback sheet.

<img src="docs/img/en-private.webp" alt="Private mode: the list shows codes such as S-06 instead of names" width="900">

> [!IMPORTANT]
> **Before you read in real pupils' work:** involve your school management and data protection officer, especially on a private
> computer. Under the EU AI Act, AI that evaluates learning outcomes is in principle high-risk. PenPal is built as a preparatory tool;
> whether the exception for such tools applies has not been legally settled. This is not legal advice. Details:
> [`docs/KONZEPT.md`](docs/KONZEPT.md#recht-keine-rechtsberatung) (German).

## What you should know first

| Limit | What it means for you |
|---|---|
| **While reading, the AI silently corrects many spelling mistakes**, 24 of 33 in a small measurement of our own. | You judge the language of handwritten work from the photo. PenPal points this out. Typed work is not affected. |
| **It does not read without mistakes.** | Checking the texts is a step of its own, with the photo next to it. |
| **Not every computer is fast enough.** Without a graphics card one page can take several minutes. | Allow for computing time. With 8 GB only a small model fits. The points it suggests are only a rough starting point. |
| **It is a tester version.** So far PenPal is used on Linux with an AMD graphics card. | The packages for Windows and macOS are tried automatically when they are built. On real Windows and Mac computers and with NVIDIA cards PenPal has **not been tested yet**. Your feedback helps. |

## Install

1. Download the package for your system from the [releases](https://github.com/Shinowak/penpal-public/releases), a little over 1 GB.
2. Follow [`docs/INSTALL.md`](docs/INSTALL.md) (German). Windows and macOS show a warning on the first start because PenPal has no paid
   signature. The guide says what to do.
3. On the first start PenPal checks your computer, sets up the AI and explains every step. The model is downloaded once, about 3 to 25 GB
   depending on your computer.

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

## Take part

Tried it, found a mistake or missing something? Open an [issue](https://github.com/Shinowak/penpal-public/issues), please **without pupils'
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
