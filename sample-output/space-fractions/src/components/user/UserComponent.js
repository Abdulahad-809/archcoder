"use strict";

const { User } = require("./User");

class UserComponent {
  constructor(storage) {
    this.storage = storage;
    this.user = new User();
  }

  /** The desktop app is single-player, so one local profile is enough. */
  getUser() {
    return this.user;
  }
}

module.exports = { UserComponent };
