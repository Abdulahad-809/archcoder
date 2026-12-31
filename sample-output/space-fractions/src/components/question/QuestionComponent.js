"use strict";

const { Question } = require("./Question");
const { QUESTION_BANK } = require("./questionBank");

const ROUND_SIZE = 8;

function shuffle(items) {
  const copy = [...items];
  for (let i = copy.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy;
}

class QuestionComponent {
  constructor(storage) {
    this.storage = storage;
    this.lastRoundIds = [];
  }

  /** Returns the whole bank, seeding it on a fresh installation. */
  async listQuestions() {
    let stored = await this.storage.getQuestions();
    if (!Array.isArray(stored) || stored.length === 0) {
      stored = QUESTION_BANK.map((q) => new Question(q).toJSON());
      await this.storage.saveQuestions(stored);
    }
    return stored.map((q) => Question.fromJSON(q));
  }

  /** Use case: Update Questions. Validate every question before saving. */
  async updateQuestions(questions) {
    const validated = questions.map((q) => (q instanceof Question ? q : Question.fromJSON(q)));
    validated.forEach((q) => Question.validate(q));
    await this.storage.saveQuestions(validated.map((q) => q.toJSON()));
    return validated;
  }

  /**
   * Picks one round. Rounds rise in difficulty: 1 easy, 2 medium, 3 hard,
   * later rounds mix the bank. A new shuffled selection is made each round.
   */
  async getRound(roundNumber) {
    const all = await this.listQuestions();
    const difficulty = ((roundNumber - 1) % 3) + 1;
    let pool;
    if (roundNumber <= 3) {
      pool = all.filter((q) => q.difficulty === difficulty);
    } else {
      // Later rounds mix the bank but avoid the questions shown last time.
      pool = all;
      const fresh = pool.filter((q) => !this.lastRoundIds.includes(q.id));
      if (fresh.length >= ROUND_SIZE) pool = fresh;
    }
    const selected = shuffle(pool).slice(0, ROUND_SIZE);
    selected.sort((a, b) => a.difficulty - b.difficulty);
    if (selected.length === 0) throw new Error("The question bank is empty");
    this.lastRoundIds = selected.map((q) => q.id);
    return selected;
  }
}

module.exports = { QuestionComponent, shuffle };
