"use strict";

const { Question } = require("../question/Question");

const State = Object.freeze({
  PLAYING: "Playing",
  PAUSED: "Paused",
  GAMEOVER: "GameOver",
});

class Game {
  /**
   * @param {string} id
   * @param {(Question|object)[]} questions
   * @param {number} round
   */
  constructor(id, questions, round = 1) {
    if (!Array.isArray(questions) || questions.length === 0) {
      throw new Error("A game needs at least one question");
    }
    this.id = id;
    this.questions = questions.map((q) => (q instanceof Question ? q : Question.fromJSON(q)));
    this.round = round;
    this.total = this.questions.length;
    this.score = 0;
    this.currentIndex = 0;
    this.correctCount = 0;
    this.answers = [];
    this.state = null;
  }

  /** State diagram transition: [*] --> Playing. */
  play() {
    if (this.state === State.PLAYING || this.state === State.PAUSED) {
      throw new Error(`Cannot play while the game is ${this.state}`);
    }
    if (this.state === State.GAMEOVER) this.#reset();
    this.state = State.PLAYING;
    return this.state;
  }

  /** State diagram transition: Playing --> Paused. */
  pause() {
    if (this.state !== State.PLAYING) {
      throw new Error(`Cannot pause from ${this.state}`);
    }
    this.state = State.PAUSED;
    return this.state;
  }

  /** State diagram transition: Paused --> Playing. */
  resume() {
    if (this.state !== State.PAUSED) {
      throw new Error(`Cannot resume from ${this.state}`);
    }
    this.state = State.PLAYING;
    return this.state;
  }

  /** State diagram transition: Playing --> GameOver. */
  gameOver() {
    if (this.state !== State.PLAYING) {
      throw new Error(`Cannot end the game from ${this.state}`);
    }
    this.state = State.GAMEOVER;
    return this.state;
  }

  currentQuestion() {
    return this.questions[this.currentIndex];
  }

  /**
   * Sequence diagram: User -> Game "submit answer", Game -> Question
   * "check answer". Returns the feedback without exposing future answers.
   */
  submitAnswer(answer) {
    if (this.state !== State.PLAYING) {
      throw new Error(`Cannot answer while the game is ${this.state}`);
    }
    const question = this.currentQuestion();
    const correct = question.checkAnswer(answer);
    const points = correct ? 100 : 0;
    this.score += points;
    if (correct) this.correctCount += 1;
    this.answers.push({
      questionId: question.id,
      answer: Question.normalize(answer),
      correct,
    });

    const questionNumber = this.currentIndex + 1;
    const gameOver = this.currentIndex + 1 >= this.total;
    if (gameOver) {
      this.gameOver();
    } else {
      this.currentIndex += 1;
    }

    return {
      correct,
      correctAnswer: question.correct,
      explanation: question.explanation,
      points,
      questionNumber,
      gameOver,
      question,
    };
  }

  /** Use case: View Score. */
  viewScore() {
    return this.score;
  }

  toJSON() {
    return {
      id: this.id,
      round: this.round,
      total: this.total,
      score: this.score,
      currentIndex: this.currentIndex,
      correctCount: this.correctCount,
      answers: this.answers,
      state: this.state,
      questions: this.questions.map((q) => (q instanceof Question ? q.toJSON() : q)),
    };
  }

  static fromJSON(data) {
    const game = new Game(data.id, data.questions, data.round);
    game.total = data.total ?? game.total;
    game.score = data.score ?? 0;
    game.currentIndex = data.currentIndex ?? 0;
    game.correctCount = data.correctCount ?? 0;
    game.answers = data.answers ?? [];
    game.state = data.state ?? null;
    return game;
  }

  #reset() {
    this.score = 0;
    this.currentIndex = 0;
    this.correctCount = 0;
    this.answers = [];
  }
}

module.exports = { Game, State };
