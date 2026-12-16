import { wimingComponents } from "./dictionary.js";

const cards = document.querySelectorAll(".card");
const backCards = document.querySelectorAll(".back-img");
const homeSection = document.querySelector(".home-section");
const header = document.querySelector("header");
const packSection = document.querySelector(".pack-section");
const pack = document.querySelector("#pack");
const saveCards = document.querySelector("#save-button");
const inventoryZone = document.querySelector(".inventaire");

const backImg = {
  common: "./assets/img/back-common.png",
  uncommon: "./assets/img/back-uncommon.png",
  rare: "./assets/img/back-rare.png",
  epic: "./assets/img/back-epic.png",
  legendary: "./assets/img/back-legendary.png",
};

let packCards = [];

const rollRarity = () => {
  const random = Math.random();

  if (random < 0.02) return "legendary"; // 2%
  if (random < 0.07) return "epic"; // 5%
  if (random < 0.2) return "rare"; // 13%
  if (random < 0.45) return "uncommon"; // 25%
  return "common"; // 55%
};

const rollComponentFromRarity = (rarity) => {
  const rarityDictionary = wimingComponents[rarity];
  const componentNames = Object.keys(rarityDictionary);
  const chosenName =
    componentNames[Math.floor(Math.random() * componentNames.length)];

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

const afficherInventaire = () => {
  if (!inventoryZone) return;

  const mycards = JSON.parse(localStorage.getItem("mycards")) || [];
  inventoryZone.innerHTML = "";

  mycards.forEach((carte) => {
    inventoryZone.innerHTML += `
      <div class="card ${carte.rarity}">
        <h3>${carte.name}</h3>
        <img src="${carte.image}" alt="${carte.name}">
        <p>${carte.description}</p>
        <p>ATK: ${carte.atk} | DFS: ${carte.dfs}</p>
      </div>
    `;
  });
};

if (pack) {
  pack.addEventListener("click", () => {
    homeSection.classList.remove("active");
    homeSection.classList.add("hidden");

    header.classList.remove("active");
    header.classList.add("hidden");

    packSection.classList.remove("hidden");
    packSection.classList.add("active");

    packCards = [];

    backCards.forEach((backCard) => {
      const rarity = rollRarity();

      backCard.src = backImg[rarity];
      backCard.dataset.rarity = rarity;
    });
  });
}

backCards.forEach((backCard, index) => {
  backCard.addEventListener("click", () => {
    const rarity = backCard.dataset.rarity;
    const result = rollComponentFromRarity(rarity);
    const card = cards[index];

    packCards.push(result);

    card.classList.add(rarity);

    card.querySelector(".card-title").textContent = result.name;
    card.querySelector(".card-p").textContent = result.description;
    card.querySelector(".card-stats-atk span").textContent = `${result.atk}`;
    card.querySelector(".card-stats-dfs span").textContent = `${result.dfs}`;
    card.querySelector(".card-img").innerHTML =
      `<img src="${result.image}" alt="${result.name}">`;

    backCard.classList.remove("active");
    backCard.classList.add("hidden");

    card.classList.remove("hidden");
    card.classList.add("active");
  });
});

if (saveCards) {
  saveCards.addEventListener("click", () => {
    const inventory = JSON.parse(localStorage.getItem("mycards")) || [];
    inventory.push(...packCards);
    localStorage.setItem("mycards", JSON.stringify(inventory));
    window.location.reload();

    packCards = [];
    afficherInventaire();
  });
}

afficherInventaire();
