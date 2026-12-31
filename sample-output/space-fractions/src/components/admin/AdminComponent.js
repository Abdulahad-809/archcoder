"use strict";

const crypto = require("crypto");
const { Admin } = require("./Admin");
const { Question } = require("../question/Question");

class AdminComponent {
  constructor(storage, questionComponent) {
    this.storage = storage;
    this.questionComponent = questionComponent;
    this.admin = new Admin();
  }

  /** First use sets the password. Later calls verify it. */
  async unlock(password) {
    validatePassword(password);
    const stored = await this.storage.getAdmin();
    if (!stored.passwordHash) {
      await this.storage.saveAdmin({ passwordHash: this.#hash(password) });
      return { created: true };
    }
    if (!this.#verify(password, stored.passwordHash)) {
      throw Object.assign(new Error("Incorrect administrator password"), { status: 401 });
    }
    return { created: false };
  }

  async verifyPassword(password) {
    const stored = await this.storage.getAdmin();
    if (!stored.passwordHash) {
      throw Object.assign(new Error("No administrator password has been set"), { status: 401 });
    }
    if (!this.#verify(password, stored.passwordHash)) {
      throw Object.assign(new Error("Incorrect administrator password"), { status: 401 });
    }
    return true;
  }

  /** Use case: Update Questions. */
  async updateQuestions(password, questions) {
    await this.verifyPassword(password);
    const converted = this.admin.updateQuestions(questions);
    converted.forEach((q) => Question.validate(q));
    await this.questionComponent.updateQuestions(converted);
    return converted.length;
  }

  #hash(password) {
    const salt = crypto.randomBytes(16).toString("hex");
    const hash = crypto.scryptSync(password, salt, 64).toString("hex");
    return `${salt}:${hash}`;
  }

  #verify(password, stored) {
    const [salt, hash] = String(stored).split(":");
    if (!salt || !hash) return false;
    const expected = Buffer.from(hash, "hex");
    const actual = crypto.scryptSync(password, salt, expected.length);
    return actual.length === expected.length && crypto.timingSafeEqual(actual, expected);
  }
}

function validatePassword(password) {
  if (typeof password !== "string" || password.length < 6) {
    throw Object.assign(new Error("Password must be at least 6 characters"), { status: 400 });
  }
}

module.exports = { AdminComponent };
