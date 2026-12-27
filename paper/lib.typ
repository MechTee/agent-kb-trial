// Data and small helpers that every part of the paper uses.
#let R = json("../analysis/results.json")
#let A = R.part_a
#let B = R.part_b
#let P = R.packages

#let n1(x) = { let s = str(calc.round(x, digits: 1)); if s.contains(".") { s } else { s + ".0" } }
#let n0(x) = str(calc.round(x))
#let signed(x) = (if x < 0 { "−" } else { "+" }) + n1(calc.abs(x))
#let ci(c) = [#signed(c.estimate) \[#signed(c.low), #signed(c.high)\]]
#let pv(p) = if p < 0.001 { "< 0.001" } else { "= " + str(calc.round(p, digits: 3)) }
#let usd(x) = "$" + (if x < 0.995 { let s = str(calc.round(x, digits: 2)); if s.len() < 4 { s + "0" } else { s } } else { let r = calc.round(x, digits: 2); let s = str(r); if not s.contains(".") { s + ".00" } else if s.split(".").at(1).len() == 1 { s + "0" } else { s } })
#let thousands(n) = { let s = str(calc.round(n)); let out = ""; for (i, c) in s.rev().clusters().enumerate() { if i > 0 and calc.rem(i, 3) == 0 { out = "," + out }; out = c + out }; out }
#let six = ("M1", "T1", "W1", "W2", "O1", "I1")
#let avg(xs) = xs.sum() / xs.len()
#let names = (R0: "Raw files", R2: "Raw + search", C1: "Raw + contextual search", M1: "Memory file", T1: "Temporal fact store", W1: "obsidian-wiki", W2: "Agent-first wiki", O1: "OKF bundle", I1: "ICM workspace", L1: "Perfect pages")
#let layouts = (L1: "Pages", L2: "Notes", L3: "Journal", L4: "Table", L5: "Fact base")

#let rule = table.hline(stroke: 0.7pt)
#let thin = table.hline(stroke: 0.35pt + luma(150))
#let small(body) = text(size: 9pt, body)
