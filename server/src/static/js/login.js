document.getElementById("login-form").addEventListener("submit", async function (event) {
  event.preventDefault();
  var errorBox = document.getElementById("login-error");
  errorBox.style.display = "none";

  var email = document.getElementById("email").value;
  var password = document.getElementById("password").value;

  try {
    var response = await fetch("/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: email, password: password }),
    });
    if (!response.ok) {
      errorBox.textContent = response.status === 401 ? "Invalid email or password." : "Sign-in failed.";
      errorBox.style.display = "block";
      return;
    }
    window.location.href = "/dashboard";
  } catch (err) {
    errorBox.textContent = "Could not reach the server.";
    errorBox.style.display = "block";
  }
});
