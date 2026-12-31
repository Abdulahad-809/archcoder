"use strict";

const { Question } = require("../question/Question");

class Admin {
  constructor(id = "admin", username = "Mission Control") {
    this.id = id;
    this.username = username;
  }

  /**
   * Use case: Update Questions. Converts plain question data into Question
   * instances and validates each one before it is persisted.
   */
  updateQuestions(questions) {
    if (!Array.isArray(questions)) {
      throw new Error("questions must be an array");
    }
    return questions.map((q) => (q instanceof Question ? q : Question.fromJSON(q)));
  }
}

module.exports = { Admin };
