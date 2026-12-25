import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../state.dart';
import '../widgets.dart';
import 'approvals.dart';
import 'chat.dart';
import 'more.dart';
import 'tasks.dart';
import 'today.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key, required this.state});

  final AppState state;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> with WidgetsBindingObserver {
  static const _every = Duration(seconds: 30);

  int _tab = 0;
  Timer? _timer;

  AppState get state => widget.state;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _watch();
  }

  @override
  void dispose() {
    _timer?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  void _watch() => _timer = Timer.periodic(_every, (_) => unawaited(state.sync()));

  @override
  void didChangeAppLifecycleState(AppLifecycleState now) {
    _timer?.cancel();
    if (now == AppLifecycleState.resumed) {
      unawaited(state.sync());
      _watch();
    }
  }

  @override
  Widget build(BuildContext context) {
    final status = state.copies[Paths.status]?.data as Map?;
    final waiting = status?['pending'] as int? ?? 0;
    final stopped = status?['stopped_at'] != null;
    const titles = ['Hoje', 'Chat', 'Tarefas', 'Aprovações', 'Mais'];
    return Scaffold(
      appBar: AppBar(title: Text(titles[_tab])),
      body: Column(
        children: [
          if (stopped)
            const Padding(
              padding: EdgeInsets.fromLTRB(16, 4, 16, 8),
              child: Notice('Parada geral ativa. O Dephus não age sozinho até você retomar.'),
            ),
          Expanded(
            child: switch (_tab) {
              0 => TodayPage(state: state),
              1 => ChatPage(state: state),
              2 => TasksPage(state: state),
              3 => ApprovalsPage(state: state),
              _ => MorePage(state: state),
            },
          ),
        ],
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _tab,
        onDestinationSelected: (tab) => setState(() => _tab = tab),
        destinations: [
          const NavigationDestination(icon: Icon(Icons.today_outlined), label: 'Hoje'),
          const NavigationDestination(icon: Icon(Icons.chat_bubble_outline), label: 'Chat'),
          const NavigationDestination(icon: Icon(Icons.checklist), label: 'Tarefas'),
          NavigationDestination(
            icon: Badge(
              isLabelVisible: waiting > 0,
              label: Text('$waiting'),
              child: const Icon(Icons.verified_user_outlined),
            ),
            label: 'Aprovações',
          ),
          const NavigationDestination(icon: Icon(Icons.menu), label: 'Mais'),
        ],
      ),
    );
  }
}
