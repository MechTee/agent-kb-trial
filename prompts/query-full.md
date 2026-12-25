Answer the question using only the knowledge base below. It is the complete content of every file, each one
headed by `=== <relative path> ===`. You have no tools; everything you need is in this message.

Today is {today}. Treat "current" as the state on that date.

<knowledge-base>
{context}
</knowledge-base>

Question: {question}

When you have the answer, end your reply with exactly one line of JSON and nothing after it:
{{"answer": <value>, "note": "<remark, may be empty>", "citations": ["<relative path of each file that supports it>"], "abstain": false}}
"answer" holds the value itself and nothing else: a full name, an id, a number, a date as YYYY-MM-DD, or one of the choices the
question offers. If the question asks for all of something, it is a JSON list. Anything you want to add goes into "note".
If the knowledge base does not state the answer, do not infer one: use "abstain": true and "answer": "not in the knowledge base".
