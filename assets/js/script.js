import { wimingComponents } from "./dictionary.js";

const test = document.querySelector("main");

const randomComponent = () => {
  const random = Math.random();
  let rarity;

  if (random < 0.02)
    rarity = "legendary"; // 2%
  else if (random < 0.07)
    rarity = "epic"; // 5%
  else if (random < 0.2)
    rarity = "rare"; // 13%
  else if (random < 0.45)
    rarity = "Uncommon"; // 25%
  else rarity = "common"; // 55%

  const rarityDictionary = wimingComponents[rarity];
  const componentNames = Object.keys(rarityDictionary);
  const chosenName =
    componentNames[Math.floor(Math.random() * componentNames.length)];

  return {
    rarity,
    name: chosenName,
    stats: rarityDictionary[chosenName],
  };
};

test.addEventListener("click", () => {
  const result = randomComponent();
  console.log(result);
});
