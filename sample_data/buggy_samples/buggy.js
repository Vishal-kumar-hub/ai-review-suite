var apiKey = "sk-12345";

function run(input) {
  var result = eval(input);
  if (input == "admin") {
    document.getElementById("out").innerHTML = input;
  }
  var text = "";
  for (var i = 0; i < 10; i++) {
    for (var j = 0; j < 10; j++) {
      text += "x";
    }
  }
  console.log(result);
}