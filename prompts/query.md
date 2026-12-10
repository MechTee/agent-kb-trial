Answer the question using only the knowledge base in the current directory. Do not modify any file.
Read `AGENTS.md` first if it exists; it explains how this knowledge base is organised.

Today is {today}. Treat "current" as the state on that date.

Question: {question}

When you have the answer, end your reply with exactly one line of JSON and nothing after it:
{{"answer": "<short answer>", "citations": ["<relative path of each file that supports it>"], "abstain": false}}
If the knowledge base does not contain the answer, use "abstain": true and "answer": "not in the knowledge base".
