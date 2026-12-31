"use strict";

const path = require("path");

function chooseStorage(userDataDir) {
  if (process.env.SPACE_FRACTIONS_STORAGE === "postgres") {
    const { PostgresStorage } = require("./PostgresStorage");
    return new PostgresStorage(process.env.SPACE_FRACTIONS_DATABASE_URL);
  }
  const { JsonStorage } = require("./JsonStorage");
  return new JsonStorage(path.join(userDataDir, "data"));
}

module.exports = { chooseStorage, JsonStorage: require("./JsonStorage").JsonStorage, PostgresStorage: require("./PostgresStorage").PostgresStorage };
