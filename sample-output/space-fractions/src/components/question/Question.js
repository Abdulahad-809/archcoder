"use strict";

class Question {
  /**
   * @param {object} data
   * @param {string} data.id
   * @param {string} data.prompt
   * @param {string[]} data.options
   * @param {string} data.correct  One of the options.
   */
  constructor(data) {
    const next = { explanation: "", visual: null, difficulty: 1, ...data };
    Question.validate(next);
    this.id = next.id;
    this.prompt = next.prompt;
    this.options = [...next.options];
    this.correct = next.correct;
    this.explanation = next.explanation;
    this.visual = next.visual;
    this.difficulty = next.difficulty;
  }

  getPrompt() {
    return this.prompt;
  }

  getOptions() {
    return [...this.options];
  }

  /** True when the submitted option text matches the correct option. */
  checkAnswer(answer) {
    return Question.normalize(answer) === Question.normalize(this.correct);
  }

  /** Admin use case: replace the editable fields, then re-validate. */
  update(fields) {
    const next = { ...this.toJSON(), ...fields };
    Question.validate(next);
    this.id = next.id;
    this.prompt = next.prompt;
    this.options = [...next.options];
    this.correct = next.correct;
    this.explanation = next.explanation;
    this.visual = next.visual;
    this.difficulty = next.difficulty;
  }

  toJSON() {
    return {
      id: this.id,
      prompt: this.prompt,
      options: [...this.options],
      correct: this.correct,
      explanation: this.explanation,
      visual: this.visual,
      difficulty: this.difficulty,
    };
  }

  static fromJSON(data) {
    return new Question(data);
  }

  static normalize(value) {
    return String(value ?? "").trim().replace(/\s+/g, " ");
  }

  static validate(q) {
    if (!q || typeof q !== "object") throw new Error("Question must be an object");
    if (typeof q.id !== "string" || !q.id.trim()) throw new Error("Question id is required");
    if (typeof q.prompt !== "string" || !q.prompt.trim()) {
      throw new Error(`Question ${q.id} needs a prompt`);
    }
    if (!Array.isArray(q.options) || q.options.length < 2) {
      throw new Error(`Question ${q.id} needs at least two options`);
    }
    if (q.options.some((o) => typeof o !== "string" || !o.trim())) {
      throw new Error(`Question ${q.id} has an empty option`);
    }
    if (new Set(q.options.map(Question.normalize)).size !== q.options.length) {
      throw new Error(`Question ${q.id} has duplicate options`);
    }
    if (!q.options.map(Question.normalize).includes(Question.normalize(q.correct))) {
      throw new Error(`Question ${q.id} correct answer must be one of the options`);
    }
    if (![1, 2, 3].includes(q.difficulty)) {
      throw new Error(`Question ${q.id} difficulty must be 1, 2 or 3`);
    }
  }
}

module.exports = { Question };
