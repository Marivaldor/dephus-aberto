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
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: state,
    builder: (_, _) => MaterialApp(
      title: 'Dephus',
      debugShowCheckedModeBanner: false,
      theme: dephusTheme(Brightness.light, state.look.color),
      darkTheme: dephusTheme(Brightness.dark, state.look.color),
      locale: const Locale('pt', 'BR'),
      supportedLocales: const [Locale('pt', 'BR')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      home: switch (state.stage) {
        Stage.opening => const Scaffold(
          body: Center(child: CircularProgressIndicator()),
        ),
        Stage.signedOut => LoginScreen(state: state),
        Stage.code => CodeScreen(state: state),
        Stage.ready => HomeScreen(state: state),
      },
    ),
  );
}
