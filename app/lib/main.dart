import 'package:material_ui/material_ui.dart';

import 'screens/home.dart';
import 'screens/login.dart';
import 'state.dart';
import 'store.dart';
import 'theme.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(DephusApp(state: AppState(store: SecureStore())..open()));
}

class DephusApp extends StatelessWidget {
  const DephusApp({super.key, required this.state});

  final AppState state;

  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'Dephus',
    debugShowCheckedModeBanner: false,
    theme: dephusTheme(Brightness.light),
    darkTheme: dephusTheme(Brightness.dark),
    locale: const Locale('pt', 'BR'),
    supportedLocales: const [Locale('pt', 'BR')],
    localizationsDelegates: GlobalMaterialLocalizations.delegates,
    home: ListenableBuilder(
      listenable: state,
      builder: (_, _) => switch (state.stage) {
        Stage.opening => const Scaffold(body: Center(child: CircularProgressIndicator())),
        Stage.signedOut => LoginScreen(state: state),
        Stage.code => CodeScreen(state: state),
        Stage.ready => HomeScreen(state: state),
      },
    ),
  );
}
