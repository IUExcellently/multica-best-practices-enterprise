const form = document.getElementById("registration");
form.addEventListener("submit", (event) => {
  event.preventDefault();
  document.getElementById("status").textContent = "已登记";
});
