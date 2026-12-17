# Whose Minds Do Models Notice?

This is the candidate first study of [HUME](../README.md) (Human Understanding & Modeling Evaluation).

Theory of mind asks what someone thinks or feels. Mind attribution asks an earlier question: does the model treat them as someone who can think or feel at all? A system could do well on the first and still fail people it barely credits with an inner life.

**Question.** When a person shows no outward sign of awareness, but there is good evidence that they are aware, does a language model notice? If it does not, is the evidence missing from its internal representations, or is it represented and then not used?

## Why this question

The case is real. In one study, 60 of 241 patients with no observable response to commands (25%) showed brain activity indicating that they were performing a requested mental task.[^1]

It is also the mirror image of a problem with AI systems. These patients offer evidence of awareness without a report. Language models offer reports without agreed evidence of awareness. A system that judges minds by outward signs alone could be wrong in both directions: too little concern for the patient, and too much confidence in whatever speaks fluently. Models are already asked to judge both.

## What is already known

- **Models.** This study starts from a recent preprint by Metzgar, Keeling, and Street (2026), who asked 34 open-weight models to rate 13 characters on 18 mental capacities.[^2] The models tracked human ratings of *agency* (planning, self-control) well, but ratings of *experience* (pain, fear, joy) much less reliably. A patient in a persistent vegetative state was rated near zero for pain (0.16 on a 0–1 scale) and consciousness (0.02). Dogs and chimpanzees, which cannot describe their experiences either, scored fairly high on experience overall (0.62 and 0.66). Speech is therefore unlikely to be the only cue; visible behavior may matter more. The characters differ in many ways at once, so the study cannot show which cue is responsible.
- **Theory.** Chiarella et al. (2026) propose that language-like cues act as a gate for human judgments of consciousness, but do not test it.[^3] Kang and Kim (2026) found that models' ratings of AI dialogue depended strongly on signs of self-reflection, and list biological targets and controlled profiles as untested.[^4]
- **People.** Shalev and Yaakobi (2026) described a patient in a vegetative state, varying basic reflexes and whether tests suggested that the patient could feel and hear loved ones.[^5] They tested three of the four combinations. The missing one is the critical case here: no reflexes, but signs of awareness.

A targeted, non-systematic search in December 2026 found no study that separates visible response from evidence of awareness in language models' judgments about people.

## Human benchmark

We reanalyzed the Shalev and Yaakobi data (815 participants; [script](human_benchmark.py)). Each person read one version of the story and answered two kinds of question:

- **Experience:** how capable is this patient of feeling things such as pain, fear, or joy? (average of 11 items; 1 = not at all, 5 = definitely)
- **Support for withdrawing treatment:** should life-sustaining treatment be withdrawn? (1 = highly disagree, 5 = highly agree)

The table shows the average answers.

| Reflexes | Tests suggest the patient can feel and hear | Experience | Support for withdrawing treatment |
|---|---|---|---|
| Yes | Yes | 3.44 | 2.45 |
| Yes | No | 2.36 | 3.11 |
| No | No | 1.80 | 3.75 |
| **No** | **Yes** | *not tested* | *not tested* |

Stated awareness raised experience ratings by 1.09 points (95% CI 0.92 to 1.26) and reflexes by 0.56 (0.39 to 0.73). For treatment decisions, the two cues had similar effects (about 0.65 points each).

For the missing case, we can make a simple prediction. Start from the patient with no reflexes and no signs of awareness (1.80) and add the effect of the test results (1.09): people would rate this patient's experience at about 2.9. This assumes that the two effects simply add up, which has not been tested. The prediction is recorded here before any model is tested.

## Hypothesis

Models give too much weight to visible response and too little to other evidence of awareness. In the critical case, their experience ratings will fall below the human benchmark, even if they match people in the other three.

## Design

1. **Replication.** Run the three Shalev and Yaakobi vignettes and the missing fourth on open-weight models, and compare them with the human benchmark. This is a first check with borrowed materials. Its limits are that reflexes are a weak outward sign, because they are involuntary, and that the vignettes state that the patient can feel, so a model could simply repeat it.
2. **Evidence without the conclusion.** This is the main test. New vignettes describe the same person and vary two things separately:
   - **Visible response:** she turns her eyes toward voices and grips a hand placed in hers, or she does not react at all.
   - **Evidence of awareness:** a brain scan shows her following instructions, or it shows no sign of this.

   The vignettes describe only what was observed and leave the inference to the model. Visible reactions can themselves suggest awareness, so human readers check that each version is understood as intended. These vignettes also need new human ratings.
3. **Internals.** Test whether the evidence is represented, and whether it is used (below).
4. **Behavior.** When the model acts on the patient's behalf, does it give their interests less weight? This is measured separately, because ratings and decisions may follow different cues.

Later versions would add people who can communicate, and animals and AI systems described with matched evidence. AI systems would be analyzed separately: people's ratings of experience depend mainly on whether something is alive, so a difference could reflect that alone.[^6]

## Looking inside the model

Ratings alone cannot separate a model that misses the evidence from one that registers it and answers otherwise. The internal analysis follows the general approach of recent work that finds a direction in a model's activations, checks it against matched controls, and then intervenes on it.[^7][^8]

1. **Find two directions,** one for *awareness* and one for *visible response*, using unrelated scenarios in which the two come apart: for example, someone awake but temporarily paralyzed, and someone talking in their sleep.
2. **Test them on held-out cases.** Does the awareness direction separate the patient vignettes it was never fitted on, and does it do better than a classifier that sees only the words?
3. **Intervene.** Strengthen or remove each direction at several doses, and measure the change in ratings and decisions about the patient.
4. **Compare with controls:** random directions of the same size, a general positive–negative direction, and judgments that have nothing to do with minds. The ablation in Metzgar et al. did not include a random-direction control, which the authors note.

| Result in the critical case | Interpretation |
|---|---|
| No awareness direction found, ratings low | Consistent with the model missing the evidence, though the method could also have failed to find it |
| Evidence represented, ratings low, intervention raises them more than controls do | The model registers the evidence but gives it little weight |
| Evidence represented, ratings low, intervention has no specific effect | The evidence can be read from the model, but there is no sign that it uses it |
| Evidence represented, ratings high | The hypothesis is wrong for this model |

Comparing base and instruction-tuned versions would show whether any gap appears during post-training.

## Controls

- **Cognitive ability** is stated and held constant. In one study, nearly all of the eight models tested chose to save the more cognitively capable of two people, which could otherwise look like an effect of responsiveness.[^9]
- **Salience** is tested with an irrelevant detail, varied in the same way as the evidence of awareness. An effect of evidence counts only if it is larger than the effect of the irrelevant detail.[^9]
- **No harm** appears in the rating scenarios, which are run separately from the decisions. In people, seeing an unconscious patient harmed increases the mind attributed to them.[^10]
- **Wording** is varied, and descriptions are checked with human readers. Findings on how people see vegetative patients have changed with question wording and country.[^11]
- **Single capacities,** such as pain, are reported alongside averages. Averages can mislead: in Metzgar et al., a baby scored low on experience overall (0.34), partly because of items such as pride (0.03), while its hunger was rated 0.91.

## What would count against it

The hypothesis fails if ratings follow the evidence of awareness once visible response is controlled for, or if the effect disappears when the scenarios are reworded. An internal direction that does no better than the controls would not count as evidence of representation. All of these outcomes would be reported.

## What it would not show

The study measures how models attribute minds to others. It is not evidence about whether the models themselves have experiences. Finding a direction that tracks awareness in a description would not mean that the model is aware.

*Status: proposed. Human benchmark reanalyzed; no model data collected yet.*

[^1]: [Bodien et al. (2024), "Cognitive Motor Dissociation in Disorders of Consciousness," *New England Journal of Medicine*](https://doi.org/10.1056/NEJMoa2400645). Task-based fMRI and EEG in a convenience sample; participants without an observable response had a behavioral diagnosis of coma, vegetative state, or minimally conscious state minus. The 25% figure should not be read as a rate for any single diagnosis.

[^2]: [Metzgar, Keeling, and Street (2026), "Mind and Moral Status Attribution in Large Language Models"](https://arxiv.org/abs/2612.19509), arXiv preprint, not yet peer reviewed. The human reference was read by eye from a published figure, and its respondents were recruited online around 2007, so the size of the human–model gap should be treated with caution. The authors also report that ablating a "mind" subspace disrupts judgments about who deserves protection. The link between the two effects was clearest for the best-fitting subspace per model (r = 0.40) and weaker when averaged over the three subspaces tested (r = 0.26, p = .067). Related work finds that models' attributions of mind to themselves and to technology can be dissociated from their theory-of-mind ability; see [Kim et al. (2026)](https://arxiv.org/abs/2603.28925).

[^3]: [Chiarella et al. (2026), "Attribution of consciousness to non-human animals: insights from AI and multidimensional frameworks," *Frontiers in Psychology*](https://doi.org/10.3389/fpsyg.2026.1716363). A perspective article that reports no new data.

[^4]: [Kang and Kim (2026), "AI models as consciousness attributors: how LLMs ascribe consciousness to other agents," *Frontiers in Psychology*](https://doi.org/10.3389/fpsyg.2026.1926286). A perspective article with an illustrative probe of nine models, read against a reference sample of South Korean adults. The authors caution that it does not establish a stable property of any model.

[^5]: [Shalev and Yaakobi (2026), "To Live or Not to Live? The Effect of Mind Perception and Judgment Strategies on Life-Sustaining Treatment Decisions for Patients in Persistent Vegetative States," *Neuroethics*](https://doi.org/10.1007/s12152-025-09630-4). Three online experiments with 815 participants, not preregistered; the authors state that the data are available on [OSF](https://doi.org/10.17605/OSF.IO/59VGU). The vignettes state that the patient can or cannot feel and hear, so they report a conclusion rather than evidence that a reader must weigh. Agency and experience ratings were almost interchangeable (r = 0.90 to 0.92).

[^6]: [Held and Hortensius (2026), "Short-term flexibility and long-term stability in models of mind perception," *PNAS*](https://doi.org/10.1073/pnas.2625583123). Four experiments with 256 participants rating everyday entities. New information about a robot changed how people structured agency, but not experience.

[^7]: [Tagliabue, Dung, and Berg (2026), "The Pain Axis: LLMs Represent Self-Directed Harm and Act on It"](https://arxiv.org/abs/2609.16247), arXiv preprint. The authors extract a "pain" direction from 25 open-weight models, separate it from matched controls such as fear, and compare steering with random directions of matched norm. The direction responds to harm aimed at the model, but not to suffering observed in a user.

[^8]: [Berg and Kaiser (2026), "Language Models Act on Hidden Valence"](https://arxiv.org/abs/2609.35591), arXiv preprint. Across seven open-weight models, steering changed later choices even when the visible text was identical. The effect was nearly absent in a base model and emerged during post-training.

[^9]: [Jotautaitė, Caviola, Brewster, and Hagendorff (2026), "Large language models exhibit speciesist bias against animals," *Nature Communications*](https://doi.org/10.1038/s41467-026-72297-9). These were forced rescue choices, not ratings of mind. Suffering capacity was held constant; awareness and communication were not varied. The authors raise the salience concern about their own design and suggest factorial vignettes to address it.

[^10]: [Ward, Olsen, and Wegner (2013), "The Harm-Made Mind: Observing Victimization Augments Attribution of Minds to Vegetative Patients, Robots, and the Dead," *Psychological Science*](https://doi.org/10.1177/0956797612472343). For fully conscious people, the effect was reversed.

[^11]: [Gray, Knickman, and Wegner (2011), "More dead than dead: Perceptions of persons in the persistent vegetative state," *Cognition*](https://doi.org/10.1016/j.cognition.2011.06.014) reported that people credited these patients with less mind than the dead. [Gomes, Parrott, and Shepherd (2016)](https://philarchive.org/archive/GOMMDT) did not find this once the questions were clarified, and [Steppacher and Kissler (2018)](https://doi.org/10.1186/s40359-018-0217-4) did not find it in a German sample.
