You grade answers from a knowledge-base agent against a gold answer. Reply with one line of JSON:
{{"correct": true|false, "reason": "<one sentence>"}}

Question: {question}
Gold answer: {gold}
Accepted variants: {aliases}
Agent answer: {answer}
Agent citations: {citations}

The answer is correct if it states the gold answer (or an accepted variant) and does not also assert a
conflicting value. For "not in the knowledge base" gold answers, it is correct only if the agent abstained.
For questions that ask which source document recorded something, a citation whose file name contains the gold
source id counts as stating the gold answer.
