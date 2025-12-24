async function loadAndFilter() {
  const input = document.getElementById("username").value.trim();
  const mode = document.getElementById("mode").value;
  const badWords = document
    .getElementById("badwords")
    .value.toLowerCase()
    .split(",")
    .map((w) => w.trim())
    .filter(Boolean);

  const username = input.replace("https://x.com/", "").replace("@", "");
  const filePath = `data/${username}_tweets.csv`;

  const status = document.getElementById("status");
  const table = document.getElementById("results");
  table.innerHTML = "";
  status.innerText = "Loading tweets...";

  try {
    const res = await fetch(filePath);
    if (!res.ok) throw new Error("CSV not found");

    const text = await res.text();
    const rows = text.split("\n").slice(1);

    let harmful = [];

    for (let row of rows) {
      if (!row.trim()) continue;
      const cols = row.split(",");
      const tweetText = cols[1]?.toLowerCase() || "";

      if (badWords.some((w) => tweetText.includes(w))) {
        harmful.push(tweetText);
      }
    }

    if (harmful.length === 0) {
      status.innerText = `✅ @${username} is a GOOD account (no harmful tweets found).`;
      return;
    }

    status.innerText = `⚠️ Found ${harmful.length} harmful tweets from @${username}`;

    harmful.forEach((t) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `<td>${t}</td>`;
      table.appendChild(tr);
    });
  } catch (err) {
    status.innerText = `❌ No tweets found. Make sure ${filePath} exists.`;
  }
}

function clearAll() {
  document.getElementById("results").innerHTML = "";
  document.getElementById("status").innerText = "Cleared.";
}
