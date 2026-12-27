You grade answers against gold answers. There are {n} independent items. Grade each one on its own.

An answer is correct if it states the gold answer and does not also assert a conflicting value as the answer.
- Wording does not matter: a paraphrase, another date format, or the German or English term for the same thing is
  correct. Extra explanation is fine, also when it mentions older values as history.
- For a set, every member must be named and no other member may be given as part of the set. Order does not matter.
- For a count, the number given as the answer must equal the gold number.
- If the gold says that the knowledge base does not hold the answer, only an answer that says so is correct.
- For a question about a source document, naming the gold id, or citing a file whose name contains it, is correct.
- Do not judge whether the gold is right. It is.

Reply with one line of JSON per item and nothing else:
{{"n": 1, "correct": true, "reason": "<a few words>"}}

{items}
