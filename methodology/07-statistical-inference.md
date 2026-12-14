# Statistical inference across research dimensions

[Decision register](README.md) · D63–D68 · [Evidence and reliability](04-evidence-and-reliability.md) · [Continuous measurement](06-silhouette-fit-volume-proportions.md#d58-preserve-continuous-measurements-alongside-descriptions)

These rules apply to prevalence, composition, co-occurrence, distribution, variation and transformation across the project. Begin with the quantity of interest, the units that contribute to it and the population the conclusion should cover. **What could have varied to produce a different answer?** The answer determines whether a statistical test or interval has a defensible interpretation.

## D63 Define the scope of inference

**A complete, correctly measured collection needs no significance test to describe it.** Identify which of the four questions below is being asked. A test can be useful even with complete coverage when the question specifies a reference process, such as an alternative ordering or repeated measurements.

| Scope | Example question | What the evidence can establish |
|---|---|---|
| One fixed collection | How many looks show broad shoulders? | If every eligible look is observed and correctly classified, the proportion is known for that collection. There is no sampling error from selecting looks. Report counts, denominators and any evidence limitations. |
| Relationships within a collection | Do broad shoulders concentrate near the finale or coincide with a narrowed waist? | Describe the concentration or overlap directly. A test asks how unusual it is under an explicit alternative arrangement of the same observations (D66). |
| Comparison of named collections | How much did mean waist narrowing change between two shows? | Compare the fixed collections on the same definition and scale. Quantify uncertainty in their measurements where possible (D64). A difference alone cannot establish its cause or persistence. |
| Generalization over time or across populations | Is this house changing direction? Is the pattern spreading across houses or reaching consumers? | Define the target seasons, houses or consumers. Examine comparable collections over time, justify house coverage for industry claims and obtain separate evidence of consumer behavior for adoption. Forecasts need evaluation on later collections. |

A complete gallery and a complete census of a feature are separate achievements. Check the show boundary and sequence under [D35–D36](04-evidence-and-reliability.md#d35-reconcile-the-collection-and-its-sequence). If only part of the show is available, describe the observed looks and identify the gap. A routine binomial interval around a complete count cannot account for an omitted look or a mistaken classification.

One show with 62 looks supplies one collection for a question about variation between collections. Repeated designs contribute to appearance counts under [D18](02-garments.md#d18-three-measures-of-prevalence). Treating those appearances as independent replications of a house decision would overstate the evidence. See [Abadie et al. (2020)](https://economics.mit.edu/sites/default/files/publications/ECTA12675.pdf#page=11) on finite populations and [Jordan (2018)](https://journals.plos.org/plosbiology/article?id=10.1371/journal.pbio.2007054) on how the scope of a claim determines what counts as independent replication.

## D64 Propagate uncertainty by source

Carry each limitation into the comparison it can affect. State which sources each reported range covers.

| Source | Treatment |
|---|---|
| Unresolved identification or eligibility | Use [D44](04-evidence-and-reliability.md#d44-carry-uncertainty-into-measurements) bounds for a fixed denominator. If item boundaries or eligibility change, recalculate under each defensible assignment. |
| Mistakes in accepted labels | Use independent audits under [D42](04-evidence-and-reliability.md#d42-validate-against-independent-observations) to assess omissions and misclassifications. Check how plausible corrections affect counts and rankings. Include uncertainty in estimated error rates. |
| Measurement variation | Compare independent readings of the same image, then comparable views of the same look. Separate tracing error from actual change during movement. Carry uncertainty in landmarks, ratios and shared references into the result. |
| Systematic bias or shared error | Check viewpoint, lighting, source selection and changes in the measurement method. Correct established bias where possible and propagate uncertainty in the correction. For unknown directional bias, show how large a shift would change the conclusion. |
| Sampling or prediction | Identify what was sampled or what future observations the model represents. Keep this uncertainty separate from uncertainty about the fixed shows. |

For prevalence bounds [L₁, U₁] and [L₂, U₂], a conservative range for the later share minus the earlier share is **[L₂ − U₁, U₂ − L₁]**. Narrow it only when joint constraints rule out combinations. Report an increase only if every feasible difference is positive, a decrease only if every difference is negative and equality if zero is the sole possibility. Otherwise name the possibilities that remain. These limits describe allowable classifications. A confidence interval needs a specified source of random variation.

### Worked example with hypothetical measurement errors

Suppose each of three collections has 50 eligible looks, all measured. For this illustration, define projected waist narrowing per look as 100 × (1 − width at the visible waistline / width at a specified lower reference line). Use comparable frontal views, the same edge definitions and a positive reference width. Average the individual percentages with equal weight. The example concerns visible outline. It gives no measure of bodily compression.

The hypothetical means are **SS27 24%, AW27 26% and SS28 35%**. Use percentage points (pp) for differences. Both models below hold the looks fixed and assume known error scales solely to illustrate the calculation.

1. **Independent errors.** Each look has independent, zero-mean normal measurement error with standard deviation 3 pp. The standard error of the difference between two means is √(3²/50 + 3²/50) = 0.60 pp.
2. **Shared camera error.** Add one residual camera offset to all looks in each show. Assume these offsets are independent between shows, independent of the individual errors and normally distributed with mean zero and standard deviation 1 pp. The standard error becomes √(0.60² + 1² + 1²) = √2.36 ≈ 1.54 pp. Averaging 50 looks leaves the shared offset intact.

| Later minus earlier | Observed difference | Independent errors only, 95% interval and p | With shared camera error, 95% interval and p |
|---|---|---|---|
| AW27 minus SS27 | +2 pp | [0.8, 3.2] pp, p ≈ 0.00086 | [−1.0, 5.0] pp, p ≈ 0.193 |
| SS28 minus AW27 | +9 pp | [7.8, 10.2] pp, p < 0.0001 | [6.0, 12.0] pp, p < 0.0001 |

Each interval uses the observed difference ± 1.96 standard errors. Each unadjusted, two-sided p-value tests zero difference under the stated measurement model. The comparisons share AW27, so their errors are related. A joint analysis must account for that dependence.

The smaller increase is sensitive to the camera assumption. The larger increase remains positive under both models. Neither calculation establishes a house trend. Actual error scales and correlations require independent evidence. An identical additive offset in both shows would cancel. A differential bias of 2 pp could erase the smaller observed increase. A camera angle that exaggerates the waist span relative to the lower span can create such bias even when uniform magnification cancels. See [NIST Technical Note 1297, section 5](https://www.nist.gov/pml/nist-technical-note-1297/nist-tn-1297-5-combined-standard-uncertainty) on combining uncertainties and [section 6](https://www.nist.gov/pml/nist-technical-note-1297/nist-tn-1297-6-expanded-uncertainty) on coverage assumptions.

## D65 Separate magnitude, statistical evidence, reliability and design relevance

| Judgment | Report |
|---|---|
| Magnitude | Direction and size in interpretable units, with the original counts or values. Show distributions when a mean could conceal opposing changes. |
| Statistical evidence | The reference model, assumptions, interval or test and the uncertainty addressed. For a complete descriptive count, explain why a sampling test is unnecessary. |
| Reliability | Coverage, independent agreement, measured error, unresolved alternatives and sensitivity to source or definition changes. |
| Design relevance | What changed visually, where it occurred and whether it recurs across distinct designs. Compare matched cases and the house's creative and historical context. Distinguish a novel proportion from the return of an established house reference. Attribute claims about intent. |

A small shift throughout a show and a striking shift confined to the finale can yield the same mean change. Examine both distribution and sequence. A p-value is the probability, under the specified null model and its assumptions, of a test statistic at least as extreme as the one observed, in the direction or directions specified. It supplies neither the probability that a hypothesis is true nor a judgment of creative importance. See the [American Statistical Association statement (2016)](https://www.amstat.org/asa/files/pdfs/p-valuestatement.pdf#page=2).

## D66 Match the method to the question and dependence

Specify what stays fixed, what can vary and which units can reasonably exchange places under the reference model. If those assumptions lack support, retain the descriptive comparison and explain the limitation.

| Question | Suitable approach and boundary |
|---|---|
| Prevalence and composition | Show shares and denominators. When comparing shows, examine changes in garment mix alongside changes within the same group. Pooling all looks weights larger shows more heavily. Averaging show shares gives each show equal weight. |
| Co-occurrence | Define same look versus same item. Compare the observed joint count with arrangements preserving the relevant totals and eligibility. If garment type constrains which features can coexist, restrict comparisons to compatible groups. |
| Sequence | Examine position, runs or concentration in a declared section. Preserve coherent blocks or repeated designs when the question requires them to move together. Check disputed ordering separately. |
| Continuous dimensions | Compare like landmarks, report typical values, spread, tails and the full distribution where useful. Check whether a changing mix of garment types explains a shift. Use paired differences for genuinely matched observations. |
| Variation and transformation | Compare appearance frequencies and distinct design variants separately. For a change to a familiar form, identify the comparison form and affected component under [D16](02-garments.md#d16-design-transformations). Keep matched variants together in a paired comparison. |
| Longitudinal change | Compare like seasons and lines or model their differences explicitly. Account for successive seasons being related, looks grouped within shows and houses represented repeatedly. Examine changes in photography and classification before interpreting a trend. |

[Lowe and Lowe (1990)](https://journals.sagepub.com/doi/10.1177/0887302X9000900107) used annual means of dress dimensions from fashion magazines to build a historical series. They found increasing variation within years without an acceleration in the rate of change of the means. Separating spread from average change also matters for runway series.

### Worked example with a hypothetical finale

In a fully classified show of 60 looks, 12 show broad shoulders. A question declared in advance asks whether broad shoulders are concentrated in the last 20 positions. There are 8/20 (40%) there and 4/40 (10%) earlier, a difference of **30 percentage points** and a fourfold ratio. Overall prevalence is 12/60 (20%). This fact requires no significance test.

Hold the 12 positives and the size of the final section fixed. If every set of 12 positions among the 60 is equally likely under the reference arrangement, the expected count in the final section is 4. The one-sided probability of 8 or more is **p ≈ 0.00952064**, obtained by summing the [hypergeometric probabilities](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.hypergeom.html) for counts 8 through 12, drawing 20 positions without replacement from 60 with 12 positives.

The result concerns this ordering relative to the stipulated arrangement. It cannot establish that the designer intended a crescendo. If coordinated groups must stay intact, compare permissible group arrangements instead. If the last 20 positions were chosen after inspecting several splits, apply D67.

## D67 Separate exploration from confirmation

**Exploration.** Record the features, windows, subgroups and alternatives examined. Report the scope of the search alongside promising patterns. When screening many valid tests, consider false discovery rate control, which limits the expected proportion of false discoveries among rejected hypotheses. Benjamini–Hochberg applies under independence or appropriate positive dependence. Benjamini–Yekutieli accommodates more general dependence at a cost in power.

**Confirmation.** Before examining the confirming evidence, specify the hypothesis, direction, unit, eligible population, measure, comparison, handling of missing evidence, test family and decision criteria. Where a single false positive across a family matters, Holm adjustment controls the probability of one or more false rejections under arbitrary dependence. Report the family size, method, raw and adjusted results. See the [R statistical documentation on multiple comparisons](https://stat.ethz.ch/R-manual/R-devel/library/stats/html/p.adjust.html).

Adjustment cannot undo an undisclosed search. Check a discovered pattern against independent evidence appropriate to the claim. A new photograph can resolve a disputed measurement in the same look. A claim about recurrence in future shows needs new collections. Keep development examples outside independent evaluation under D42.

## D68 Test meaningful stability

Define **stability** as remaining within justified limits of change for a stated feature, population and period. Set the lower and upper bounds before evaluating the comparison. Explain them in the original units using visual reference cases and the smallest change that would alter the design interpretation. Check whether measurement precision can distinguish changes of that size. Do not widen the bounds merely to accommodate poor evidence.

- For a complete fixed comparison, compare the observed change and its defensible uncertainty range with the bounds. A range that crosses a boundary leaves meaningful stability unresolved.
- Where an inferential model is justified, use two one-sided tests (TOST) for equivalence. Test whether the change exceeds the lower bound and falls below the upper bound. Both tests must succeed at the chosen level. For a single comparison with matching tests at 5% each, the corresponding two-sided 90% confidence interval must lie entirely inside the bounds. This illustrates the calculation, without prescribing a project threshold. See [Lakens (2017)](https://journals.sagepub.com/doi/10.1177/1948550617697177).

Failure to detect a difference alone cannot establish stability. Check whether the uncertainty interval excludes changes large enough to matter. A precisely measured small difference can be statistically detectable and fall wholly within the equivalence bounds. State which aspect is stable. A stable average can coexist with a shift in the extremes, garment mix or placement in the show.

**Status.** The examples are hypothetical. Their numerical assumptions, reference arrangements and decision levels establish no calibrated cutoffs or performance results. Record any future implementation and independent validation separately under [D46](04-evidence-and-reliability.md#d46-distinguish-approval-from-evidence-of-performance).
