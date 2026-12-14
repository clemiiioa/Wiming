import { wimingComponents } from "./dictionary.js";

const cards = document.querySelectorAll(".card");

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

  // 1. Il manquait cette ligne pour récupérer le tableau du composant !
  const stats = rarityDictionary[chosenName];

  return {
    rarity,
    name: chosenName,
    atk: stats[0],
    dfs: stats[1],
    description: stats[2],
    image: stats[3],
  };
};

cards.forEach((card) => {
  card.addEventListener(
    "click",
    () => {
      const result = randomComponent();

      const title = card.querySelector(".card-title");
      const paragraph = card.querySelector(".card-p");
      const cardStats1 = card.querySelector(".card-stats-atk");
      const cardStats2 = card.querySelector(".card-stats-dfs");

      // 2. On utilise les propriétés nommées + .textContent partout
      title.textContent = result.name;
      paragraph.textContent = result.description;
      cardStats1.textContent = result.atk;
      cardStats2.textContent = result.dfs;
    },
    { once: true },
  );
});

const homeSection = document.querySelector(".home-section");
const packSection = document.querySelector(".pack-section");
const pack = document.querySelector("#pack");

pack.addEventListener("click", () => {
  homeSection.classList.remove("active");
  homeSection.classList.add("hidden");

  packSection.classList.remove("hidden");
  packSection.classList.add("active");
});
