Answer the question using only the knowledge base below. It is the complete content of every file, each one
headed by `=== <relative path> ===`. You have no tools; everything you need is in this message.

Today is {today}. Treat "current" as the state on that date.

<knowledge-base>
{context}
</knowledge-base>

Question: {question}

When you have the answer, end your reply with exactly one line of JSON and nothing after it:
{{"answer": "<short answer>", "citations": ["<relative path of each file that supports it>"], "abstain": false}}
If the knowledge base does not contain the answer, use "abstain": true and "answer": "not in the knowledge base".
