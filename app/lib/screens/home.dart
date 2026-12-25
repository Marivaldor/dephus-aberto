import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../avatar.dart';
import '../state.dart';
import '../widgets.dart';
import 'approvals.dart';
import 'chat.dart';
import 'conversation.dart';
import 'more.dart';
import 'tasks.dart';
import 'today.dart';

String greeting(DateTime now) => switch (now.hour) {
  < 5 || >= 18 => 'Boa noite',
  < 12 => 'Bom dia',
  _ => 'Boa tarde',
};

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

  void _watch() =>
      _timer = Timer.periodic(_every, (_) => unawaited(state.sync()));

  @override
  void didChangeAppLifecycleState(AppLifecycleState now) {
    _timer?.cancel();
    if (now == AppLifecycleState.resumed) {
      unawaited(state.sync());
      _watch();
    }
  }

  /// O que espera pelo dono, em uma frase.
  static String _news(int waiting, int unread, {required bool known}) {
    if (!known) return '';
    final news = [
      if (waiting == 1) '1 pedido espera a sua aprovação',
      if (waiting > 1) '$waiting pedidos esperam a sua aprovação',
      if (unread == 1) '1 aviso é novo',
      if (unread > 1) '$unread avisos são novos',
    ];
    return news.isEmpty
        ? 'Nada espera por você agora.'
        : '${news.join(' e ')}.';
  }

  Future<void> _talk() => Navigator.push(
    context,
    MaterialPageRoute<void>(
      builder: (_) => ConversationScreen(state: state, context: 'pessoal'),
    ),
  );

  @override
  Widget build(BuildContext context) {
    final status = state.copies[Paths.status]?.data as Map?;
    final waiting = status?['pending'] as int? ?? 0;
    final stopped = status?['stopped_at'] != null;
    final unread = status?['unread'] as int? ?? 0;
    const titles = ['', 'Chat', 'Tarefas', 'Aprovações', 'Mais'];
    final mood = stopped
        ? Mood.asleep
        : waiting > 0
        ? Mood.asking
        : Mood.ready;
    return Scaffold(
      body: Column(
        children: [
          if (_tab != 0) ...[
            StageBand(look: state.look, mood: mood, title: titles[_tab]),
            const SizedBox(height: 12),
          ],
          if (stopped)
            const Padding(
              padding: EdgeInsets.fromLTRB(16, 4, 16, 8),
              child: Notice(
                'Parada geral ativa. O Dephus não age sozinho até você retomar.',
              ),
            ),
          Expanded(
            child: switch (_tab) {
              0 => TodayPage(
                state: state,
                header: [
                  StageBand(
                    look: state.look,
                    mood: mood,
                    large: true,
                    title: greeting(DateTime.now()),
                    note: _news(waiting, unread, known: status != null),
                  ),
                  Padding(
                    padding: const EdgeInsets.fromLTRB(16, 16, 16, 12),
                    child: _TalkButton(onPressed: _talk),
                  ),
                ],
              ),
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
          const NavigationDestination(
            icon: Icon(Icons.today_outlined),
            label: 'Hoje',
          ),
          const NavigationDestination(
            icon: Icon(Icons.chat_bubble_outline),
            label: 'Chat',
          ),
          const NavigationDestination(
            icon: Icon(Icons.checklist),
            label: 'Tarefas',
          ),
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

/// Parece o campo do chat e abre uma conversa nova, no contexto pessoal.
class _TalkButton extends StatelessWidget {
  const _TalkButton({required this.onPressed});

  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return Semantics(
      button: true,
      child: Material(
        color: colors.surfaceContainer,
        shape: StadiumBorder(side: BorderSide(color: colors.outline, width: 2)),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onPressed,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(20, 6, 6, 6),
            child: Row(
              children: [
                Expanded(
                  child: Text(
                    'Fale com o Dephus',
                    style: TextStyle(
                      fontSize: 16,
                      color: colors.onSurfaceVariant,
                    ),
                  ),
                ),
                CircleAvatar(
                  radius: 22,
                  backgroundColor: colors.primary,
                  foregroundColor: colors.onPrimary,
                  child: const Icon(Icons.chat_bubble_outline, size: 20),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
