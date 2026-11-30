Auto Eval and Self-Improvement for Agentic Search

Eval -> win/loss patterns -> hypotheses -> intervention experiments -> product suggestions

Purpose of each step:
Eval: extract quality signals from competitors
win/loss patterns: common failure modes
hypotheses: link failure modes to gaps in the trajectory and features, the 'why'
intervention: verify hypotheses with experiments, correlation is not causation
product suggestions: concrete action items for improving the product

Eval Setup:
The eval is a SxS comparison between Firecrawl and each of its competitors, Exa, Parallel, and Claude web search. So for each query, we have two answers returned by a simulated user agent. Rubrics include coverage, freshness, grounding, and constraint satisfaction. An LLM judge assesses the two sides using the rubrics and assigns final score. Three judges are used to minimize model bias, e.g. Sol, Opus, Argon. We get a win/loss ratio and an overall score against each competitor.

Human approvals:
Most of the eval pipeline is automated, but we still need human approvals/inputs at several critical junctions (similar to AutoBenchmark):
Eval: sampling - ensure the sample is representative or properly stratified, rubrics - ensure they capture the most important aspects of quality
Loss patterns: real losses - ensure the losses are real and meaningful
Hypothesis: ensure the hypothesized trajectory/feature gaps are credible, grounding them in real product understanding
Interventions: ensure the interventions are faithful proxy for product changes and properly controlled.

Caveats / Limitations:
Data accuracy: We are skipping data verification. For web data (non-proprietary), we can verify data accuracy using a system similar to Exa's ATLAS. For proprietary data, verification strategies will vary.

Comparability: We have to make sure the differences in performances are attributable to key capabilities we want to test. Each competitor offers slightly different search capabilities. For example, we can test just search and fetch, or agentic search (vendor's agent). Also, we can enable or disable Claude web search in the user agent. A proper design requires us to emulating the most realistic user experience and control for nuance factors to isolate key capabilities to test, e.g Claude web search can muddle the trajectory.

Human subjectivity: We are simulating human perception of quality with LLM judges. This is why it is critical to inspect the rubrics. However, we should solicit feedback from additional channels to ground our eval in reality: 1) UI/UX studies, 2) paid raters, 3) customer feedback.

interventions: The interventions were prompt nudges acting as proxy for product changes. The conclusions are best-effort, need to be further verified.

Eval noise: there are different sources of noise that can render the eval less useful: the rubrics are too subjective, the LLM judges are unreliable and biased, and search results are stochastic. Luckily there are migtigations for each of these problems. E.g. use judge agreement to hillclimb rubric objectivity, use multiple LLM judge and randomize results orders, use aggregate scores to average out noise in individual queries.

