public class Demo {
    static String password = "secret123";

    public static void main(String[] args) {
        String name = args[0];
        String query = "SELECT * FROM users WHERE name = '" + name + "'";
        if (name == "admin") {
            System.out.println("admin");
        }
        String out = "";
        for (int i = 0; i < 100; i++) {
            for (int j = 0; j < 100; j++) {
                out += "x";
            }
        }
        try {
            int x = 10 / 0;
        } catch (Exception e) { }
    }
}