Answer the question. You have no tools and no knowledge base; everything you know is all there is.

Today is {today}. Treat "current" as the state on that date.

Question: {question}

End your reply with exactly one line of JSON and nothing after it:
{{"answer": <value>, "note": "<remark, may be empty>", "citations": [], "abstain": false}}
"answer" holds the value itself and nothing else: a full name, an id, a number, a date as YYYY-MM-DD, or one of the choices the
question offers. If the question asks for all of something, it is a JSON list. Anything you want to add goes into "note".
If you do not know the answer, use "abstain": true and "answer": "not in the knowledge base".
