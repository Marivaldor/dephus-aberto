from apps.accounts.models import Avatar
from apps.core.db import data_scope

PATH = "/api/v1/avatar"


def test_avatar_comeca_no_padrao_e_guarda_so_o_que_mudou(signed_in, owner):
    assert signed_in.get(PATH).json() == {
        "color": "buriti",
        "eyes": "redondos",
        "accessory": "nenhum",
    }
    assert signed_in.send("patch", PATH, {"color": "ipe"}).status_code == 200
    changed = signed_in.send("patch", PATH, {"accessory": "fones"}).json()
    assert changed == {"color": "ipe", "eyes": "redondos", "accessory": "fones"}
    assert signed_in.get(PATH).json() == changed
    with data_scope(owner.pk):
        assert Avatar.objects.count() == 1


def test_avatar_recusa_opcao_desconhecida(signed_in):
    assert signed_in.send("patch", PATH, {"color": "url(x)"}).status_code == 400
    assert signed_in.get(PATH).json()["color"] == "buriti"


def test_avatar_e_so_do_dono(signed_in, other_user):
    signed_in.send("patch", PATH, {"color": "arara"})
    with data_scope(other_user.pk):
        assert not Avatar.objects.exists()


def test_avatar_sem_sessao(db_as_app, client):
    assert client.get(PATH).status_code in (401, 403)
