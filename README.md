# Practice question app: days 1 to 12

Type topics you studied, get multiple choice or written answer questions from Gemini, answer them, and see which topics are weakest.
Written answers are marked by the AI against hidden marking points. The AI only says which points you covered, and the score is worked out by the app.
Also includes the code runner (C++ and Python through a self-hosted Piston sandbox).

## You need
- Python 3.10 or newer
- A free Gemini API key from https://aistudio.google.com/apikey
- Docker, only for the code runner at /code (see day 1 notes below)

## Run the quiz
```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt      # new: python-dotenv
cp .env.example .env                 # Windows: copy .env.example .env
# open .env and paste your key after GEMINI_API_KEY=
python app.py
```
Open http://127.0.0.1:5000, type a topic, and press Generate quiz.

## Code questions
Pick **Code question** as the format. The AI writes a problem with test cases and a reference solution.
The app runs that solution on the tests first and drops the question if they disagree.
You solve it in C++ or Python. **Run** is free practice, and **Submit for marking** runs your code against all tests (some hidden) and counts once.
This needs Piston running (`docker compose up -d`, then `python setup_runtimes.py` once).

## Predict the output
Pick **Predict the output**. The AI writes a short C++ or Python program. You type what it prints.
The answer is the real output from the sandbox, and the question is dropped if the AI's own prediction disagrees. Needs Piston running.

## Weak topics
The progress table shows a bar for each topic. A topic needs work after at least 2 answers with a score under 70%.
**Practice my weakest topics** starts a quiz on up to 3 of them, using the format, difficulty and count currently chosen above.

## Run the code runner too (day 1)
```bash
docker compose up -d
python setup_runtimes.py             # once
```
Then open http://127.0.0.1:5000/code.

## If something fails
| Message | What to do |
| --- | --- |
| GEMINI_API_KEY is not set | Check `.env` exists in this folder and has your key |
| Gemini rejected the request (400 or 403) | Key is wrong, or the model name in `.env` is not available to you |
| Free limit reached | Wait a minute. Fewer questions per quiz use less quota |
| The AI could not mark this answer | Submit again. It happens when the AI's reply is malformed |
| Cannot reach Piston | Start Docker, then `docker compose up -d`. Code questions need it |
| Only 3 of 5 questions usable | Normal sometimes. The app drops broken AI questions |

Your free-tier prompts may be used by Google to improve its products, so do not type personal information as topics.
Keep this on your own computer: there is no login or rate limit yet.

## Keyboard shortcuts (day 13)
- Multiple choice: press 1-4 to answer, Enter on "Next question" to continue.
- Written and predict-the-output answers: Ctrl+Enter submits.
- Code editor: Tab inserts 4 spaces (Esc then Tab leaves the editor), Ctrl+Enter runs the code.
