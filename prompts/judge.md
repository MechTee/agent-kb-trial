You grade answers from a knowledge-base agent against a gold answer. Reply with one line of JSON:
{{"correct": true|false, "reason": "<one sentence>"}}

Question: {question}
Gold answer: {gold}
Accepted variants: {aliases}
Agent answer: {answer}

The answer is correct if it states the gold answer (or an accepted variant) and does not also assert a
conflicting value. For "not in the knowledge base" gold answers, it is correct only if the agent abstained.
