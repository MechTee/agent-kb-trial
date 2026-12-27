# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy==2.3.5", "scipy==1.16.3"]
# ///
"""Gate G8: does the analysis find what is there, and nothing else?

Simulated studies with known effects go through the code that analyses the real ones. Questions have their own difficulty,
shared by both agents and all arms of a world. An arm can suit one world better than another (`fit`, the same for both
agents), and every store an agent builds has its own luck (`build`).

    uv run analysis/simulate.py
"""

import numpy as np

import stats

SPREAD, PRIVATE = 1.6, 0.8  # sd of question difficulty on the logistic scale: common to both agents, and own to each


def study(rng, effects, base, worlds, questions, fit, build, built, agents=2):
    """Accuracy per world and arm, averaged over the agents."""
    arms = len(effects)
    common = rng.normal(0, SPREAD, (worlds, 1, questions, 1))
    difficulty = common + rng.normal(0, PRIVATE, (worlds, agents, questions, 1))
    truth = base + effects + rng.normal(0, 1, (worlds, 1, arms)) * fit + rng.normal(0, 1, (worlds, agents, arms)) * build * built
    truth = np.clip(truth, 0.02, 0.98)
    # the shift that gives this accuracy on average over normally distributed difficulties
    shift = np.log(truth / (1 - truth)) * np.sqrt(1 + np.pi * (SPREAD ** 2 + PRIVATE ** 2) / 8)
    chance = 1 / (1 + np.exp(-(difficulty + shift[:, :, None, :])))
    return (rng.random(chance.shape) < chance).mean(axis=2).mean(axis=1)


def part_b(sims=1000, sizes=(3, 4), questions=200, agents=2):
    arms = ["R0", "R2", "C1", "M1", "T1", "W1", "W2", "O1", "I1"]
    built = np.array([a not in ("R0", "R2") for a in arms])
    group = np.array([a in ("M1", "T1", "W1", "W2", "O1", "I1") for a in arms])
    print(f"Part B: nine arms against R0, {agents} agent(s), {questions} questions per world and agent\n"
          "worlds   fit  build  effect | false alarms  coverage | one arm found  group of six found")
    for worlds in sizes:
        for fit, build in ((0.0, 0.01), (0.01, 0.02), (0.02, 0.03)):
            for effect in (0.0, 0.05, 0.08):
                rng = np.random.default_rng(7)
                alarm = cover = found = together = 0
                for _ in range(sims):
                    one = np.zeros(9)
                    one[5] = effect
                    result = stats.versus(study(rng, one, 0.72, worlds, questions, fit, build, built, agents), arms, "R0")
                    alarm += any(r["p_holm"] < 0.05 for a, r in result.items() if a != "W1" or not effect)
                    cover += np.mean([r["low"] <= one[arms.index(a)] <= r["high"] for a, r in result.items()])
                    found += result["W1"]["p_holm"] < 0.05
                    y = study(rng, group * effect, 0.72, worlds, questions, fit, build, built, agents)
                    together += stats.contrast(y, group / group.sum() - (np.arange(9) == 0))["p"] < 0.05
                print(f"{worlds:6d}  {fit:4.2f}  {build:5.2f}  {effect:6.2f} | {alarm / sims:12.3f}  {cover / sims:8.3f} | {found / sims:13.2f}  {together / sims:18.2f}", flush=True)


def part_a(sims=1000):
    print("\nPart A: five layouts, all pairs, stores written by code\nworlds  questions   fit  effect | false alarms | pairs with an effect found")
    for worlds, questions in ((4, 150), (6, 150)):
        for fit in (0.0, 0.01):
            for effect in (0.0, 0.03, 0.05):
                rng = np.random.default_rng(9)
                one = np.array([-effect, 0, 0, 0, 0])
                alarm = found = 0
                for _ in range(sims):
                    pairs = stats.all_pairs(study(rng, one, 0.97, worlds, questions, fit, 0.0, np.zeros(5)), list("abcde"))
                    alarm += any(r["p"] < 0.05 for (a, b), r in pairs.items() if "a" not in (a, b) or not effect)
                    found += np.mean([r["p"] < 0.05 for (a, b), r in pairs.items() if "a" in (a, b)])
                print(f"{worlds:6d}  {questions:9d}  {fit:4.2f}  {effect:6.2f} | {alarm / sims:12.3f} | {found / sims:12.2f}", flush=True)


if __name__ == "__main__":
    part_b()  # the design that was planned
    part_b(sizes=(4,), questions=108, agents=1)  # the design that ran, see the tenth amendment
    part_a()
