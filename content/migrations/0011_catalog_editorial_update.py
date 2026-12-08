from hashlib import sha256

from django.db import migrations
from django.db.models import Value
from django.db.models.functions import Replace


JALAPENO_SAUSAGE_SLUG = "product-f570fe8dd69611f10a8018b400463392"
MUSHROOM_SAUSAGE_SLUG = "product-1efdc863d69711f10a80131500478c0c"
TOMATO_SAUSAGE_SLUG = "product-9df816cfe01111f10a801d5500259a54"
FISH_SAUSAGE_BASE = (
    "В основу входят кусочки филе форели, филе горбуши, фарш минтая, пеламида и скумбрия."
)

# Product slug, prior description digest, revised storefront copy, confirmed smoking category.
PRODUCT_REVISIONS = (
    ("1-db98e0de56b711f10a8004f5001cebf8",
     "f2ccea4d9009418572d9a6644dc73ec7e6f7fc86f72c8b740a0dca354235e737",
     "У угря плотная, маслянистая мякоть и насыщенный вкус с ароматом копчения.", None),
    ("4-b4251de356ba11f10a800fed001cce7b",
     "22f7698bf91fd7445e14808781ded7297b95c9e0e2635f93044326626a672e8d",
     "В каждом ломтике — слои четырёх видов рыбы. Холодное копчение добавляет аромат всему рулету.", "kholodnoe-kopchenie"),
    ("product-e6a11fa45c2311f10a800e18001becd6",
     "0182e1ec6ca0180fe8ba9f58d791484b64abd76fa45cdc4d7cf890aeeb089c24",
     "У юколы из форели нежная, слегка маслянистая мякоть и мягкий вкус с ароматом холодного копчения.", "kholodnoe-kopchenie"),
    ("product-37ab7409650811f10a8015fd000139f8",
     "e448359c9831df948840f37a0b904db4bed552c93fb077404fbe72fe198ed476",
     "Плотная светлая мякоть судака сохраняет форму в тонкой нарезке. Копчение дополняет её мягкий вкус.", "kholodnoe-kopchenie"),
    ("product-b597601c66fd11f10a8017cb0026551c",
     "4141fcd2cb19147cd6ad0ba2d81fd789d9bfc6fddb7156eea2e8f4ecb5ce55e9",
     "Стейк трески горячего копчения. Светлая мякоть легко разделяется на крупные слои.", "goryachee-kopchenie"),
    ("product-2e132556683111f10a8017cb003408f4",
     "d5c8f005b214298195450df3620763270e60eb377f9b84e1f2b289a47d232792",
     "Плотная, маслянистая мякоть с насыщенным вкусом скумбрии и ароматом холодного копчения.", "kholodnoe-kopchenie"),
    ("17-3b2183646f4411f10a8014330000b245",
     "c309f72180c6c8fd3e9ea3d5d59baa3869c40614e8627147f4caa278e7bdfd63",
     "У корюшки мягкий рыбный вкус, который дополняет аромат холодного копчения.", "kholodnoe-kopchenie"),
    ("product-78f88b1079de11f10a801d8700086a5c",
     "6a92bebf76b17b24a424f946d06d867add7c2feae5d4d6dc297273be118a8732",
     "Нежное маслянистое филе сельди с выраженным вкусом рыбы и ароматом холодного копчения.", "kholodnoe-kopchenie"),
    ("product-96272c7a79df11f10a80002d0008fd11",
     "80d6d170db7de1f2ea1dbfb41bb65c4c176b2b087ebc027ab342b553b06703da",
     "У пеламиды плотная мякоть и выраженный рыбный вкус с дымной нотой.", "kholodnoe-kopchenie"),
    ("product-37a7f58679e011f10a800da100088d53",
     "d152fa34d3d662c473a193160e2e412cb25c7d0e2bb8dbb2d8b5455069c6db28",
     "У камбалы мягкий вкус и аромат холодного копчения. Наличие икры уточняйте при заказе.", "kholodnoe-kopchenie"),
    ("product-c5b595d77a3e11f10a800ed90000dfff",
     "34684d143c3cd31d7878b5f3be309f96001dc5ad2365a40e9523f9bdc5657fcc",
     "У вяленой камбалы плотная мякоть и мягкий рыбный вкус. Наличие икры уточняйте при заказе.", None),
    ("product-ad6c9d11811b11f10a800dc4001e9e91",
     "a62376dd9d92256a7798555b6db9d8970dc81f40c739620f4dc77e0f9865aa95",
     "Юкола из нерки холодного копчения. У нерки плотная мякоть и насыщенный лососевый вкус.", "kholodnoe-kopchenie"),
    ("product-5d027dbb874e11f10a80053d000c11b4",
     "8bfa58c7dc24c9a61627ad692c3bdbcd63fba0140a58b2e427592aca04b64445",
     "У филе тунца плотная мякоть, которая держит форму в тонкой нарезке. Холодное копчение добавляет дымную ноту.", "kholodnoe-kopchenie"),
    ("product-7a9d8d0f874e11f10a8009fd000b91cd",
     "721c084d6a8477d09e2264e27179bd4f30fc292db67b6ed0381d0278e1bd15e5",
     "У филе марлина плотная, волокнистая мякоть и выраженный аромат холодного копчения.", "kholodnoe-kopchenie"),
    ("product-1254ce36875111f10a8009fd000c01c9",
     "753c4ad86c230d73b10db2066ae770436a9706e24a9c9113574c04464314f6ed",
     "Порционные рулетики на шпажках. У скумбрии мягкая, маслянистая мякоть и насыщенный вкус.", "goryachee-kopchenie"),
    ("product-48595398875111f10a801d05000cc01f",
     "43f06ad5eed35db6b31e7fe922959b1e1f33d6eb3c1571730f51ea11d83679f1",
     "Филе масляной рыбы холодного копчения удобно нарезать тонкими ломтиками.", "kholodnoe-kopchenie"),
    ("product-ff6838e48f0411f10a800d640028a70a",
     "31b018c6dd1a06b8c6e2724cef17f1dc60c73b7d358733f7015a51d3959b908b",
     "Рыба раскрыта вдоль в разделке «бабочка». У мякоти плотная текстура и выраженный рыбный вкус.", "kholodnoe-kopchenie"),
    ("product-3a4522288f0511f10a8010840028b1fb",
     "13585e87e7d57bc44c2129ce864c183dcd9a94b259c3535781712e42d8e6f7ff",
     "У потрошёной речной форели нежная мякоть и мягкий рыбный вкус с ароматом холодного копчения.", "kholodnoe-kopchenie"),
    ("17-250755b5966511f10a800cb0001e92e0",
     "087e51fef0918230bee5537724a663bef8f8eddee355890f9b50f40863c113c7",
     "У вяленой корюшки плотная мякоть и выраженный рыбный вкус.", None),
    ("product-a2fd728f9d6c11f10a8009070012d8c7",
     "7078bd9dd84a95c118a9305968637851d7221fec47af6715912bb8df8f2f14f2",
     "У потрошёной форели нежная мякоть и мягкий вкус, который дополняет аромат холодного копчения.", "kholodnoe-kopchenie"),
    ("product-2cdece0ba2c911f10a80181f0010efd9",
     "363961b29a7c4f3547ea42be35d9902ae16d5731ed274c912bb1547abb9ce5a3",
     "Мякоть хвостовой части легко отделять от костей небольшими порциями. Во вкусе заметен аромат горячего копчения.", "goryachee-kopchenie"),
    ("product-c6818edfa6b511f10a801059001130f2",
     "92cbf27430ec822cbb71290711ffb616ae9557c897b2c14bac2fb7392adde34b",
     "Подвяленная форель с нежным вкусом. Мякоть слегка уплотняется при подвяливании и сохраняет сочность.", None),
    ("product-f137b8baa79011f10a800bf500137d7a",
     "c99c07e3d98dbc526f6cf5634d2fbb3b08cf45011dc2e173ea95d892b9ea3a1b",
     "Подвяленная скумбрия с насыщенным вкусом. Сочная, маслянистая мякоть держит форму при нарезке.", None),
    ("product-eb3c1a16ab5911f10a80138200860789",
     "bfe1cd4facb7e8a7c0d7df7edb852a39004e3d5fa0de8b2870f632f7c5bb2afd",
     "Потрошёная речная форель с нежной мякотью и мягким вкусом. Горячее копчение добавляет дымный аромат.", "goryachee-kopchenie"),
    ("product-6acc1f11ab5a11f10a8019ac0085dec4",
     "9e671094ff34d7c05bcf51c7d9bfa43a71d1d0aadafca463ef7cf1c8dc23e27d",
     "Палтус горячего копчения с плотной белой мякотью и мягким вкусом.", "goryachee-kopchenie"),
    ("product-2ada6323ad1011f10a800c03001739fd",
     "ab7f7585d6c0b37f268e0cf1f9d3b07e966be37d61a3940f7a18c72181252481",
     "Замороженный фарш из красной рыбы. После размораживания из него можно приготовить котлеты или фрикадельки.", None),
    ("product-2d8abfffadf311f10a8002f3001bfd90",
     "bf7065c786cbbe15df4fe17f87c76382d212227e2acb699cbe71f9f661e28df5",
     "У камбалы горячего копчения нежная мякоть и мягкий рыбный вкус.", "goryachee-kopchenie"),
    ("product-72208bdbadf311f10a800d36001bb1a6",
     "8887783b904d3f44dfe7022dbff2fde3f669b8c9b52fa1e0f78cc1801c9f0299",
     "У морского окуня светлая, плотная мякоть, которая разделяется на слои. Во вкусе заметен аромат горячего копчения.", None),
    ("product-9f438ed2adf311f10a801505001cb4ff",
     "e6efe934104dc9c9af12dd7c50ca5a189a39214b93216ad29abbc8350ea4508d",
     "У сельди мягкая, маслянистая мякоть и насыщенный вкус с дымной нотой.", "goryachee-kopchenie"),
    ("product-cbea3636adf311f10a8003fa001d4497",
     "b919f9f7f4bc33020973eacc3d7f93cfc0675ca9f59a4831343c39e791c8591f",
     "Мелкие икринки минтая дают закуске зернистую текстуру. Горячее копчение добавляет дымный аромат.", "goryachee-kopchenie"),
    ("product-c1c45512ae7f11f10a801ae10023b3f8",
     "f238e4fbb97f7a3e7a5ffde150301a341df37bad07d1a6b375d85cf242f1faca",
     "В рыбных головах больше всего мякоти у щёк. При варке аромат копчения переходит в бульон.", "goryachee-kopchenie"),
    ("product-1bc218d7ae8011f10a801de90023d702",
     "08c165c4ae18c8794f39d00bc0e6c22e5a8d50b7f485e308a9b3d0e5b8e57327",
     "Мякоть вдоль хребта легко снять небольшими порциями. В ней хорошо чувствуется аромат горячего копчения.", "goryachee-kopchenie"),
    ("product-5fd839d9b19f11f10a80115a002d45cd",
     "1e2624c49339b6170e09c06798f31664e918e04cb05021c94d9296f765bb3813",
     "У лакедры плотная, маслянистая мякоть и насыщенный рыбный вкус с ароматом холодного копчения.", "kholodnoe-kopchenie"),
    ("product-dd7c92d9b35311f10a80151200137819",
     "ae58911388612fcf6c26600864fa39034adf765bf9152e458d7b95bbaf9d15fc",
     "Скумбрия без головы с мягкой, маслянистой мякотью. Её легко разделить вилкой на крупные кусочки.", "goryachee-kopchenie"),
    ("product-ab92d593b72411f10a80116d000ad6f0",
     "d2f4a15ac6428d8f642c54b4948bf5492e892f44586af79e5e18b09841c2beb9",
     "Поперечный стейк нерки с плотной мякотью и насыщенным лососевым вкусом. Горячее копчение добавляет дымный аромат.", "goryachee-kopchenie"),
    ("product-51924e2673cb11f10a80152100366deb",
     "1fa975553d13f4f05b3ef2e96e54023f4b951f5b139e7680074aa1a3691aeebc",
     "Стейк форели горячего копчения с нежной мякотью и мягким рыбным вкусом.", None),
    ("1200-3de3a60c875511f10a8002cb000ce8d1",
     "65b6b221a667394e79dfe5a3a11dde3bd813cfa4bdec6fed8257ed0e13fc7281",
     "У филе угря плотная, маслянистая мякоть с выраженным рыбным вкусом и ароматом горячего копчения.", None),
    ("product-ba666cdbb2b211f10a80115f0021c129",
     "829cf14089aabf17141473b6eb2686967c0467eb4674ccb90026095fec374ca5",
     "Светлая мякоть морского окуня с мягким вкусом и ароматом холодного копчения.", None),
    ("product-9b09b17db80d11f10a8014bd001403ac",
     "a68be9cdcb3ca5b82397d9706dea3f164884451ec729000914b1851d23f28111",
     "Теша — брюшная часть нерки. У неё сочная мякоть и насыщенный лососевый вкус.", None),
    ("product-ab54d0adbcd411f10a8002d7001d49c0",
     "b6a1f8647f60a8c09d25a40892931270502881f57196ac3ec1e298f1fa9775d7",
     "Балык делают из спинки нерки. У него плотная мякоть, которая держит форму в тонкой нарезке.", None),
    ("product-c73cc645be5911f10a800d0800149d2c",
     "236526dc46da9dfdc879e92dffbc9e006517cb5737ec7ee2d7428f1f46156675",
     "Горбуша горячего копчения с мягким вкусом. Нежная мякоть легко разделяется на крупные хлопья.", None),
    ("product-cc7ddd1cbe5b11f10a800e5100164490",
     "21ba2fe858c301f9d230800856b600d3daf1b15ecdeff81587d912b58c7470d9",
     "Лакедра холодного копчения продаётся тушкой. У неё плотная, маслянистая мякоть и насыщенный вкус.", None),
    ("product-62524eb9c86e11f10a80113700a70e50",
     "137cb2fdb87588da680c2280fbab4a29b01c67335e7cf1811932d3b813027060",
     "Лещ горячего копчения с мягкой мякотью и дымным ароматом. В рыбе есть мелкие кости.", None),
    ("product-1841ffb5c88c11f10a800f2500b312aa",
     "71beda6dd233ae2be4ce2f23209484f4001277e91dff29f07c87c324475ee547",
     "У сериореллы плотная мякоть, которая держит форму в тонкой нарезке. Холодное копчение добавляет дымный аромат.", None),
    ("product-61eb45ffc88c11f10a800c5000b029d0",
     "ac5b0abbd2a52a3dde433f99c4d7220d229acc9d5fc4c4b55b8c860e17f40030",
     "У терпуга плотная мякоть с выраженным рыбным вкусом и ароматом холодного копчения.", None),
    ("product-8ed160a4cb9311f10a8009290045c35e",
     "34679227261170a4797ff14a36dfc79f3cf6df7fd5706f7810b67f2a789c77ac",
     "У сельди маслянистая мякоть и характерный насыщенный вкус с ароматом холодного копчения.", None),
    ("product-f124c81ecc6a11f10a80117400297df0",
     "6aff0e54e288835f041f5e066acd98a8dc8a538f5bade917ed73d3ee3ab5aac0",
     "У вяленой камбалы плотная мякоть, которую удобно отделять от костей небольшими порциями.", None),
    ("product-a9baec06ceed11f10a8008c20036a359",
     "b2544942a38820a3b0c61a6120f1d6c3b14fcdf19b16276c14acc890d9f14c51",
     "Лещ раскрыт вдоль в разделке «пласт». С плоской тушки удобно снимать мякоть порциями.", None),
    ("product-dae118d7d11011f10a8016bf00437fff",
     "4ba2dfb00bcddababde69b380b95250dd66d25de2695cfcfafb7ae84844d554d",
     "Теша — брюшная часть форели. У неё нежная, маслянистая мякоть с ароматом холодного копчения.", None),
    ("product-7dacfe3fd11511f10a8019100043e5ab",
     "934a2393bd2330dcc38882a752e7af78f4b5f566618f9b4180f0cc65cb920bb1",
     "У вомера плоская тушка и мягкий вкус. Холодное копчение добавляет дымный аромат.", None),
    ("product-dd133fa1d44c11f10a80009a00110ddf",
     "c0f8c0eb368b55faa1b3040b5b48421248fafd721fe7f088816fb993347c9858",
     "У речного окуня светлая, плотная мякоть с мягким рыбным вкусом и ароматом горячего копчения.", None),
    ("product-5ca3e7ccd69611f10a8004c30046d5a5",
     "bec1bfc96d69a44370941a554defd5cfa9c6e93550cd8b5535b81b099adeb9d4",
     "Колбаса с ароматом горячего копчения для нарезки. Состав уточняйте при заказе.", None),
    ("product-b24a5bc9d69611f10a800cda0046a760",
     "ede75dbbdda33cf42879f4cbd2db48ae44a18e7ceb4c12135c34cf0f6417fbe9",
     "Вяленая рыбная закуска небольшими порциями. Вид рыбы уточняйте при заказе.", None),
    (JALAPENO_SAUSAGE_SLUG,
     "f84c137497377a3db2828980a4758a57781d79676c5d3be3a6d0f0335ffb0607",
     FISH_SAUSAGE_BASE, None),
    (MUSHROOM_SAUSAGE_SLUG,
     "221a11ad9630b0ee9e23f3be469245093c87a6ecb8c6f9632223e165f9214c55",
     FISH_SAUSAGE_BASE, None),
    ("product-7d05be88d7cc11f10a8004da00210216",
     "ec28705b5d3a5da2c7c4622c7110dd6ef4d88986f05501d5103e0c40d774c909",
     "У конгрио горячего копчения светлая мякоть, которая сохраняет форму в крупных кусочках.", None),
    ("product-cb1cda8ad7cc11f10a80197e0021ecc1",
     "87c8e2d2ec70ab0ed0b6403255f4d05a0133ef3887b27903bccc475409684ada",
     "У конгрио плотная светлая мякоть с мягким вкусом и ароматом холодного копчения.", None),
    ("product-7cc616a4df5c11f10a8011090017023c",
     "40ebb5cfa0cbcd284a329d2e320646cdc23ee03aaca83f6ab28944d48ed6917d",
     "Креветки на шпажках с упругой мякотью и лёгкой сладостью. Холодное копчение добавляет дымный аромат.", None),
    (TOMATO_SAUSAGE_SLUG,
     "2f7eb025ccdc83750645033b38767c2302423a37b41fbed50de0287c9eb39244",
     FISH_SAUSAGE_BASE, None),
)

PELAMIDA_SLUG = "product-96272c7a79df11f10a80002d0008fd11"
PELAMIDA_ABBREVIATED = "Пеламида холодного копчения, разделка ПБГ."
PELAMIDA_PLAIN_LANGUAGE = "Пеламида холодного копчения, потрошёная, без головы."
SAUSAGE_REVISIONS = (
    (
        JALAPENO_SAUSAGE_SLUG,
        "Острые колбаски гриль",
        "Колбаски гриль «с халапенью»",
        "Острые колбаски гриль горячего копчения.",
        "Рыбные колбаски горячего копчения с халапенью.",
        "Острые колбаски гриль с халапеньо",
    ),
    (
        MUSHROOM_SAUSAGE_SLUG,
        "Колбаски гриль с грибами",
        "Рыбные колбаски гриль с грибами",
        "Колбаски гриль с грибами горячего копчения.",
        "Рыбные колбаски горячего копчения с грибами.",
        "Колбаски гриль с грибами",
    ),
    (
        TOMATO_SAUSAGE_SLUG,
        "Колбаски гриль с томатами",
        "Рыбные колбаски гриль с томатами",
        "Колбаски гриль с томатами горячего копчения.",
        "Рыбные колбаски горячего копчения с томатами.",
        "Колбаски гриль с томатами",
    ),
)


def update_sausage_labels(products, images):
    for slug, old_name, name, old_short_description, short_description, old_photo_label in SAUSAGE_REVISIONS:
        sausage = products.filter(slug=slug)
        sausage.filter(name=old_name).update(name=name)
        sausage.filter(short_description=old_short_description).update(short_description=short_description)
        photos = images.filter(product__slug=slug)
        photos.filter(alt_text__in=(old_name, old_photo_label)).update(alt_text=name)
        photos.filter(alt_text=f"Иллюстрация: {old_name}").update(alt_text=f"Иллюстрация: {name}")


def revise_product_copy(apps, schema_editor):
    database = schema_editor.connection.alias
    Product = apps.get_model("catalog", "Product")
    ProductImage = apps.get_model("catalog", "ProductImage")
    Category = apps.get_model("catalog", "Category")
    products = Product.objects.using(database)
    category_ids = dict(Category.objects.using(database).values_list("slug", "pk"))
    smoked_category_id = category_ids.get("kopchenaya-ryba")
    revisions = {
        slug: (previous_digest, description, smoking_category)
        for slug, previous_digest, description, smoking_category in PRODUCT_REVISIONS
    }
    existing = products.filter(slug__in=revisions).order_by("pk").select_for_update().values_list(
        "pk", "slug", "description", "category_id",
    )
    for pk, slug, previous_description, category_id in existing:
        previous_digest, new_description, smoking_category = revisions[slug]
        updates = {}
        if sha256(previous_description.encode("utf-8")).hexdigest() == previous_digest:
            updates["description"] = new_description
        target_category_id = category_ids.get(smoking_category)
        if target_category_id is not None and category_id == smoked_category_id:
            updates["category_id"] = target_category_id
        if updates:
            products.filter(pk=pk).update(**updates)

    pelamida = products.filter(slug=PELAMIDA_SLUG)
    pelamida.filter(short_description=PELAMIDA_ABBREVIATED).update(short_description=PELAMIDA_PLAIN_LANGUAGE)
    pelamida.filter(seo_description__contains=PELAMIDA_ABBREVIATED).update(
        seo_description=Replace(
            "seo_description", Value(PELAMIDA_ABBREVIATED), Value(PELAMIDA_PLAIN_LANGUAGE),
        ),
    )
    update_sausage_labels(products, ProductImage.objects.using(database))


class Migration(migrations.Migration):
    dependencies = [
        ("content", "0010_storefront_copy"),
    ]

    operations = [migrations.RunPython(revise_product_copy, migrations.RunPython.noop)]
