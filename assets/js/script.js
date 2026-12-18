import { wimingComponents } from "./dictionary.js";

const cards = document.querySelectorAll(".card");
const backCards = document.querySelectorAll(".back-img");
const homeSection = document.querySelector(".home-section");
const header = document.querySelector("header");
const packSection = document.querySelector(".pack-section");
const pack = document.querySelector(".home-section button");
const saveCards = document.querySelector("#save-button");
const inventoryZone = document.querySelector(".inventory");
const proba = document.querySelector(".proba-main");
const stats = document.querySelector(".stats-section");
const timer = document.querySelector(".timer");
const openPack = document.querySelector(".open-pack");
const statsCards = document.querySelector(".completion-count");
const packDelay = document.querySelector(".timer-main");
const easterEgg = document.querySelector(".easter-egg");
const easterEggmsg = document.querySelector(".easter-egg-message");
let easterEggClicks = 0;

let cardCounter = Number(localStorage.getItem("cardCounter")) || 0;
let tempsRestant = 120;

if (timer && openPack) {
  timer.textContent = `Packs dispo : ${cardCounter} | Prochain dans : ${tempsRestant}s`;
  openPack.disabled = cardCounter === 0;

  const time = setInterval(() => {
    if (tempsRestant > 0) {
      tempsRestant--;
    } else {
      cardCounter++;
      localStorage.setItem("cardCounter", cardCounter);
      console.log("Packs disponibles :", cardCounter);
      tempsRestant = 600;
    }

    timer.textContent = `Packs dispo : ${cardCounter} | Prochain dans : ${tempsRestant}s`;
    openPack.disabled = cardCounter === 0;
  }, 1000);
}

const backImg = {
  common: "../assets/img/back-common.png",
  uncommon: "../assets/img/back-uncommon.png",
  rare: "../assets/img/back-rare.png",
  epic: "../assets/img/back-epic.png",
  legendary: "../assets/img/back-legendary.png",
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

  const groupedCards = {};

  mycards.forEach((card) => {
    const key = `${card.rarity}-${card.name}`;

    if (groupedCards[key]) {
      groupedCards[key].count++;
    } else {
      groupedCards[key] = { ...card, count: 1 };
    }
  });

  Object.values(groupedCards).forEach((card) => {
    const countBadge =
      card.count > 1 ? `<div class="card-count">x${card.count}</div>` : "";

    inventoryZone.innerHTML += `
      <div class="card ${card.rarity}">
        <div class="card-badge">
          <span>${card.rarity[0].toUpperCase()}</span>
        </div>
        <div class="card-img">
          <img src="${card.image}" alt="${card.name}" />
        </div>
        <div class="card-content">
          <h2 class="card-title">${card.name}</h2>
          <p class="card-p">${card.description}</p>
        </div>
        <div class="card-stats">
          <p class="card-stats-atk">
            <img src="../assets/img/swords.png" alt="" /><span>${card.atk}</span>
          </p>
          <p class="card-stats-dfs">
            <img src="../assets/img/security.png" alt="" /><span>${card.dfs}</span>
          </p>
        </div class="badge-count">
        ${countBadge}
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

    proba.classList.remove("active");
    proba.classList.add("hidden");

    stats.classList.remove("active");
    stats.classList.add("hidden");

    packDelay.classList.remove("active");
    packDelay.classList.add("hidden");

    cardCounter--;
    localStorage.setItem("cardCounter", cardCounter);
    openPack.disabled = cardCounter === 0;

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

const progressCircle = document.querySelector(".progress-circle");
const completionPercent = document.querySelector(".completion-percent");

if (stats) {
  const mycards = JSON.parse(localStorage.getItem("mycards")) || [];
  const cartesUniques = new Set(mycards.map((c) => `${c.rarity}-${c.name}`));
  const nbSauvegardees = cartesUniques.size;

  localStorage.setItem("nbSauvegardees", nbSauvegardees);

  let totalCartes = 0;
  for (const rarityDict of Object.values(wimingComponents)) {
    totalCartes += Object.keys(rarityDict).length;
  }

  statsCards.textContent = `${nbSauvegardees} / ${totalCartes} cartes`;

  const pourcentage =
    totalCartes > 0 ? Math.round((nbSauvegardees / totalCartes) * 100) : 0;

  if (completionPercent) {
    completionPercent.textContent = `${pourcentage}%`;
  }
  if (progressCircle) {
    progressCircle.style.setProperty("--progress", pourcentage);
  }
}

easterEgg.addEventListener("click", (event) => {
  easterEggClicks++;
  console.log(easterEggClicks);
  if (easterEggClicks === 10) {
    easterEggmsg.classList.remove("hidden");
    easterEggmsg.classList.add("active");
    cardCounter++;
    localStorage.setItem("cardCounter", cardCounter);
  }
});
