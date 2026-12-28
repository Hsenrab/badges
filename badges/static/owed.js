const form = document.getElementById("owed-form");
const selectAll = document.getElementById("select-all");
const choices = [...form.querySelectorAll('input[name="pair"]')];

function updateSelectAll() {
  const selected = choices.filter((choice) => choice.checked).length;
  selectAll.checked = selected === choices.length;
  selectAll.indeterminate = selected > 0 && selected < choices.length;
}

document.getElementById("select-all-label").hidden = false;
selectAll.addEventListener("change", () => {
  choices.forEach((choice) => { choice.checked = selectAll.checked; });
});
choices.forEach((choice) => choice.addEventListener("change", updateSelectAll));
updateSelectAll();
