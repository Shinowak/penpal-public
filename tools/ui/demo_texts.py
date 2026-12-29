"""The words of the invented class for demo_library.py, English and German. Everything here is made up: the pupils, their
answers, the judgements and the assistant's answer (written by hand as examples, not by an AI model)."""

LENA, TOMAS, SOFIA = "Lena Moreau", "Tomás Ferreira", "Sofia Lindqvist"

TEXTS = {
    "en": {
        "class": "History S5", "title": "Test: The Industrial Revolution",
        "guidance": "Source work counts most: details from the report and a reasoned judgement. Spelling hardly. Encourage "
                    "the weaker ones.",
        "A1": {"title": "Causes", "task": "Explain why the Industrial Revolution began in Britain.",
               "expect": ["Names the steam engine as a key invention", "Explains why coal and iron mattered for factories",
                          "Gives a reason why Britain industrialised first"]},
        "A2": {"title": "Source analysis",
               "task": "Analyse the factory report (1833) and judge the effects of industrialisation on children.",
               "expect": ["Uses the source (factory report, 1833) correctly", "Describes working conditions of children",
                          "Weighs positive and negative effects", "Reaches a justified judgement"]},
        "short": ["Task 1", "The steam engine and coal were important", "for the first factories in Britain."],
        "assessed": {
            LENA: {
                "lines": ["Task 1", "The Industrial Revolution began in Britain because",
                          "it had a lot of coal and iron near the rivers.", "The steam engine by James Watt made factories",
                          "independent from water power. Britain also had", "colonies, so there was money and a big market.",
                          "", "Task 2", "The factory report of 1833 shows that children",
                          "worked up to 12 hours a day in the cotton mills.", "They were beaten when they fell asleep. On the",
                          "other hand families needed the wages. In my", "opinion the effects on children were mostly",
                          "negative, because they had no school and got ill."],
                "checks": {
                    "A1": (27, [("full", "The steam engine by James Watt made factories independent from water power.", ""),
                                ("full", "The Industrial Revolution began in Britain because it had a lot of coal and iron", ""),
                                ("partial", "colonies, so there was money and a big market.",
                                 "Reason named, the link to trade only hinted at.")]),
                    "A2": (56, [("full", "The factory report of 1833 shows that children worked up to 12 hours a day", ""),
                                ("full", "worked up to 12 hours a day in the cotton mills.", ""),
                                ("partial", "On the other hand families needed the wages.", "Only one positive effect, not developed."),
                                ("full", "In my opinion the effects on children were mostly negative, because they had no school", "")])},
                "comment": {"A1": "Steam engine, coal and iron explained; the colonies only hinted at as a reason.",
                            "A2": "Precise details from the report and a clear judgement; the positive side stays short."},
                "feedback": {"overall": "You explain the causes clearly and use the source with precise details. Your judgement is "
                                        "well founded; weigh the positive side a little more next time.",
                             "strengths": ["Precise use of the source", "Clear judgement with a reason"],
                             "development": ["Develop both sides before judging"]},
                "first": "Strong source work, judgement convincing.",
                "compare": "Both rate the source work and the judgement highly. The checklist also notes that the positive side stays "
                           "short."},
            TOMAS: {
                "lines": ["Task 1", "Britain had coal and iron and the steam engine.", "Factories could be built everywhere.",
                          "", "Task 2", "In the source children work very long.", "It was hard and dangerous for them. Some",
                          "children died. I think it was bad."],
                "checks": {
                    "A1": (15, [("full", "Britain had coal and iron and the steam engine.", ""),
                                ("partial", "Factories could be built everywhere.", "Named, but not explained."),
                                ("missing", "", "No reason why Britain was first.")]),
                    "A2": (28, [("partial", "In the source children work very long.", "No details from the source."),
                                ("full", "It was hard and dangerous for them.", "Hard and dangerous work named."),
                                ("missing", "", "Only negative effects."),
                                ("partial", "I think it was bad.", "Judgement without a reason.")])},
                "comment": {"A1": "Key invention named; why Britain came first is missing.",
                            "A2": "The source is hardly used and the judgement has no reason."},
                "feedback": {"overall": "You know the key invention and see that child labour was dangerous. Use details from the "
                                        "source and give reasons for your judgement.",
                             "strengths": ["Knows the key invention"], "development": ["Quote the source", "Give reasons"]},
                "first": "Knows the basics, hardly uses the source.",
                "compare": "Both see the same: the basics are there, the source is hardly used. The checklist also misses a reason "
                           "why Britain came first."},
            SOFIA: {
                "lines": ["Task 1", "The steam engine was the most important", "invention. Factories needed coal for the engines",
                          "and iron for the machines. Britain had both.", "", "Task 2", "The report of 1833 says children started",
                          "at six in the morning. The work was hard and", "dangerous. Families got money, but the children",
                          "lost their health, so it was wrong."],
                "checks": {
                    "A1": (26, [("full", "The steam engine was the most important invention.", ""),
                                ("full", "Factories needed coal for the engines and iron for the machines.", ""),
                                ("partial", "Britain had both.",
                                 "Raw materials named, other reasons are missing.")]),
                    "A2": (49, [("full", "The report of 1833 says children started at six in the morning.", ""),
                                ("partial", "The work was hard and dangerous.", "Hard and dangerous work named."),
                                ("partial", "Families got money, but the children lost their health", "Both sides named briefly."),
                                ("full", "the children lost their health, so it was wrong.", "")])},
                "comment": {"A1": "Coal and iron explained well; a further reason for Britain would complete it.",
                            "A2": "Uses the report and gives a reason for the judgement; working conditions stay short."},
                "feedback": {"overall": "You explain well why coal and iron mattered, and you give a reason for your judgement. Add "
                                        "more details about the working day.",
                             "strengths": ["Explains with reasons", "Uses the source"],
                             "development": ["Describe the working conditions in more detail"]},
                "first": "Solid, good explanation of coal and iron.",
                "compare": "Both value the explanation of coal and iron. The checklist also credits the reasoned judgement."}},
        "chat": ("Why only partly for the source? He does mention it.",
                 "The expectation asks for the factory report of 1833 to be used correctly. Tomás writes “In the source children work "
                 "very long.” That refers to the source, but gives no detail such as the working hours or the year.\n\nYour guidance "
                 "says that weaker pupils should be encouraged. If the reference alone is worth a little more to you, the "
                 "change to 32 points above would fit.", "Refers to the source without details; a little more credit for the reference."),
        "consistency": {"reason": "Both describe the work as hard and dangerous without further details, but one is judged as met "
                                  "and the other as partly met.",
                        "options": {"favor": "Both name the main point, and the expectation asks only for a description.",
                                    "against": "Hours or punishments from the report are missing in both answers.", "middle": ""}}},
    "de": {
        "class": "Geschichte S5", "title": "Die Industrielle Revolution",
        "guidance": "Die Arbeit mit der Quelle zählt am meisten: Einzelheiten aus dem Bericht und ein begründetes Urteil. "
                    "Rechtschreibung kaum. Schwächere ermutigen.",
        "A1": {"title": "Ursachen", "task": "Erkläre, warum die Industrielle Revolution in Großbritannien begann.",
               "expect": ["Nennt die Dampfmaschine als wichtige Erfindung", "Erklärt, warum Kohle und Eisen für Fabriken wichtig waren",
                          "Nennt einen Grund, warum Großbritannien zuerst industrialisiert wurde"]},
        "A2": {"title": "Quellenarbeit",
               "task": "Untersuche den Fabrikbericht (1833) und beurteile die Folgen der Industrialisierung für Kinder.",
               "expect": ["Nutzt die Quelle (Fabrikbericht, 1833) richtig", "Beschreibt die Arbeitsbedingungen der Kinder",
                          "Wägt positive und negative Folgen ab", "Kommt zu einem begründeten Urteil"]},
        "short": ["Aufgabe 1", "Die Dampfmaschine und die Kohle waren wichtig", "für die ersten Fabriken in England."],
        "assessed": {
            LENA: {
                "lines": ["Aufgabe 1", "Die Industrielle Revolution begann in England,", "weil es dort viel Kohle und Eisen gab.",
                          "Die Dampfmaschine von James Watt machte", "Fabriken unabhängig vom Wasser. England hatte",
                          "auch Kolonien, also Geld und einen großen Markt.", "", "Aufgabe 2",
                          "Der Fabrikbericht von 1833 zeigt, dass Kinder", "bis zu 12 Stunden am Tag arbeiten mussten.",
                          "Sie wurden geschlagen, wenn sie einschliefen.", "Aber die Familien brauchten den Lohn. Ich finde,",
                          "die Folgen waren vor allem schlecht, weil die", "Kinder nicht zur Schule gingen und krank wurden."],
                "checks": {
                    "A1": (27, [("full", "Die Dampfmaschine von James Watt machte Fabriken unabhängig vom Wasser.", ""),
                                ("full", "weil es dort viel Kohle und Eisen gab.", ""),
                                ("partial", "England hatte auch Kolonien, also Geld und einen großen Markt.",
                                 "Grund genannt, der Zusammenhang mit dem Handel nur angedeutet.")]),
                    "A2": (56, [("full", "Der Fabrikbericht von 1833 zeigt, dass Kinder bis zu 12 Stunden am Tag arbeiten mussten.", ""),
                                ("full", "bis zu 12 Stunden am Tag arbeiten mussten.", ""),
                                ("partial", "Aber die Familien brauchten den Lohn.", "Nur eine positive Folge, nicht ausgeführt."),
                                ("full", "die Folgen waren vor allem schlecht, weil die Kinder nicht zur Schule gingen", "")])},
                "comment": {"A1": "Dampfmaschine, Kohle und Eisen erklärt; die Kolonien als Grund nur angedeutet.",
                            "A2": "Genaue Einzelheiten aus dem Bericht und ein klares Urteil; die positive Seite bleibt kurz."},
                "feedback": {"overall": "Du erklärst die Ursachen klar und nutzt die Quelle mit genauen Einzelheiten. Dein Urteil ist "
                                        "gut begründet; wäge beim nächsten Mal die positive Seite etwas mehr ab.",
                             "strengths": ["Genaue Arbeit mit der Quelle", "Klares, begründetes Urteil"],
                             "development": ["Vor dem Urteil beide Seiten ausführen"]},
                "first": "Starke Quellenarbeit, Urteil überzeugt.",
                "compare": "Beide schätzen Quellenarbeit und Urteil hoch ein. Die Checkliste vermerkt zusätzlich, dass die positive "
                           "Seite kurz bleibt."},
            TOMAS: {
                "lines": ["Aufgabe 1", "England hatte Kohle, Eisen und die Dampfmaschine.", "Fabriken konnte man überall bauen.", "",
                          "Aufgabe 2", "In der Quelle arbeiten Kinder sehr lange.", "Es war schwer und gefährlich für sie. Manche",
                          "Kinder starben. Ich finde das schlimm."],
                "checks": {
                    "A1": (15, [("full", "England hatte Kohle, Eisen und die Dampfmaschine.", ""),
                                ("partial", "Fabriken konnte man überall bauen.", "Genannt, aber nicht erklärt."),
                                ("missing", "", "Kein Grund, warum England zuerst.")]),
                    "A2": (28, [("partial", "In der Quelle arbeiten Kinder sehr lange.", "Keine Einzelheiten aus der Quelle."),
                                ("full", "Es war schwer und gefährlich für sie.", "Schwere und gefährliche Arbeit genannt."),
                                ("missing", "", "Nur negative Folgen."),
                                ("partial", "Ich finde das schlimm.", "Urteil ohne Begründung.")])},
                "comment": {"A1": "Wichtige Erfindung genannt; warum England zuerst an der Reihe war, fehlt.",
                            "A2": "Die Quelle ist kaum genutzt, und das Urteil hat keine Begründung."},
                "feedback": {"overall": "Du kennst die wichtige Erfindung und siehst, dass Kinderarbeit gefährlich war. Nutze "
                                        "Einzelheiten aus der Quelle und begründe dein Urteil.",
                             "strengths": ["Kennt die wichtige Erfindung"],
                             "development": ["Aus der Quelle zitieren", "Begründungen geben"]},
                "first": "Kennt die Grundlagen, nutzt die Quelle kaum.",
                "compare": "Beide sehen dasselbe: Die Grundlagen sind da, die Quelle ist kaum genutzt. Der Checkliste fehlt außerdem "
                           "ein Grund, warum England zuerst."},
            SOFIA: {
                "lines": ["Aufgabe 1", "Die Dampfmaschine war die wichtigste Erfindung.", "Fabriken brauchten Kohle für die Maschinen und",
                          "Eisen, um sie zu bauen. England hatte beides.", "", "Aufgabe 2",
                          "Im Bericht von 1833 steht, dass Kinder um", "sechs Uhr anfingen. Die Arbeit war schwer und",
                          "gefährlich. Familien bekamen Geld, aber die", "Kinder wurden krank, darum war es falsch."],
                "checks": {
                    "A1": (26, [("full", "Die Dampfmaschine war die wichtigste Erfindung.", ""),
                                ("full", "Fabriken brauchten Kohle für die Maschinen und Eisen, um sie zu bauen.", ""),
                                ("partial", "England hatte beides.", "Rohstoffe genannt, andere Gründe fehlen.")]),
                    "A2": (49, [("full", "Im Bericht von 1833 steht, dass Kinder um sechs Uhr anfingen.", ""),
                                ("partial", "Die Arbeit war schwer und gefährlich.", "Schwere und gefährliche Arbeit genannt."),
                                ("partial", "Familien bekamen Geld, aber die Kinder wurden krank", "Beide Seiten kurz genannt."),
                                ("full", "Kinder wurden krank, darum war es falsch.", "")])},
                "comment": {"A1": "Kohle und Eisen gut erklärt; ein weiterer Grund für England würde es abrunden.",
                            "A2": "Nutzt den Bericht und begründet das Urteil; die Arbeitsbedingungen bleiben knapp."},
                "feedback": {"overall": "Du erklärst gut, warum Kohle und Eisen wichtig waren, und begründest dein Urteil. Beschreibe "
                                        "den Arbeitstag noch genauer.",
                             "strengths": ["Erklärt mit Begründung", "Nutzt die Quelle"],
                             "development": ["Arbeitsbedingungen genauer beschreiben"]},
                "first": "Solide, Kohle und Eisen gut erklärt.",
                "compare": "Beide schätzen die Erklärung zu Kohle und Eisen. Die Checkliste rechnet zusätzlich das begründete Urteil an."}},
        "chat": ("Warum bei der Quelle nur teilweise? Er erwähnt sie doch.",
                 "Die Erwartung verlangt, dass der Fabrikbericht von 1833 richtig genutzt wird. Tomás schreibt: „In der Quelle arbeiten "
                 "Kinder sehr lange.“ Das bezieht sich auf die Quelle, nennt aber keine Einzelheit wie die Arbeitszeit oder das "
                 "Jahr.\n\nIn deinen Vorgaben steht, dass Schwächere ermutigt werden sollen. Wenn dir der Bezug allein etwas mehr "
                 "wert ist, passt der Änderungsvorschlag oben mit 32 Punkten.", "Bezug zur Quelle ohne Einzelheiten; etwas mehr Punkte für den Bezug."),
        "consistency": {"reason": "Beide beschreiben die Arbeit als schwer und gefährlich, ohne weitere Einzelheiten. Einmal gilt die "
                                  "Erwartung als erfüllt, einmal als teilweise erfüllt.",
                        "options": {"favor": "Beide nennen das Wesentliche, und die Erwartung verlangt nur eine Beschreibung.",
                                    "against": "In beiden Antworten fehlen Arbeitszeiten oder Strafen aus dem Bericht.", "middle": ""}}},
}
